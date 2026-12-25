"""The HTTP API with fake routing and weather."""

from datetime import timedelta

import pytest
from django.core.cache import caches
from django.utils import timezone
from rest_framework.test import APIClient

from api import services
from domain.forecast import HourlyForecast
from domain.routes import Point
from providers.geometry import Path, miles_along
from providers.http import ProviderUnavailable, RequestRefused
from providers.routers import RoutePath


class FakeRouter:
    name, truck_aware = "fake", True
    failure = None

    def direct(self, origin, destination):
        if self.failure:
            raise self.failure
        return [self._road(bend, 2 + abs(bend)) for bend in (0, 0.5, -0.5)]

    def via(self, origin, via, destination):
        raise RequestRefused

    @staticmethod
    def _road(bend, hours):
        points = (Point(40, -100), Point(40 + bend, -99), Point(40, -98))
        miles = miles_along(points)
        return RoutePath(Path(points, miles, tuple(hours * 3600 * m / miles[-1] for m in miles)))


class FakeWeather:
    def __init__(self, wind=10.0):
        self.wind, self.requested = wind, []

    def fetch(self, cells, start, hours):
        cells = list(cells)
        self.requested += cells
        self.last_hour = start + timedelta(hours=hours - 1)
        if self.wind is None:
            return {}
        wind, dry = (self.wind,) * hours, (0.0,) * hours
        return {cell: HourlyForecast(start, wind, dry, dry) for cell in cells}


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    for cache in caches.all(initialized_only=False):
        cache.clear()
    router, weather = FakeRouter(), FakeWeather()
    monkeypatch.setattr(services, "ROUTERS", (router,))
    monkeypatch.setattr(services, "WEATHER", weather)
    return router, weather


@pytest.fixture
def client():
    return APIClient()


def body(**changes):
    return {
        "origin": {"lat": 40, "lon": -100},
        "destination": {"lat": 40, "lon": -98},
        "departure": (timezone.now() + timedelta(hours=2)).isoformat(),
        "load_lb": 20_000,
        "spacing_miles": 25,
    } | changes


def test_plan_returns_three_ranked_routes(client):
    response = client.post("/api/plans", body(), format="json")
    data = response.json()
    assert response.status_code == 200
    assert data["verdict"] == "recommended"
    assert data["recommended_route_id"] == data["routes"][0]["id"] == "A"
    assert len(data["routes"]) == 3
    route = data["routes"][0]
    assert route["miles_by_risk"]["low"] == pytest.approx(route["distance_miles"], abs=0.2)
    assert route["checkpoints"][0]["risk"] == "low"


def test_load_weight_reaches_the_rules(client, fakes):
    fakes[1].wind = 50.0
    light = client.post("/api/plans", body(load_lb=30_000), format="json").json()
    heavy = client.post("/api/plans", body(load_lb=30_001), format="json").json()
    assert light["verdict"] == "recommended"
    assert heavy["verdict"] == "do_not_depart"
    assert heavy["recommended_route_id"] is None


def test_weather_outage_is_unknown_not_low(client, fakes):
    fakes[1].wind = None
    data = client.post("/api/plans", body(), format="json").json()
    assert data["verdict"] == "not_enough_data"
    assert data["routes"][0]["checkpoints"][0]["risk"] is None
    assert data["routes"][0]["average_risk"] is None


def test_heatmap_shares_the_snapshot_and_covers_48_hours(client, fakes):
    snapshot_id = client.post("/api/plans", body(), format="json").json()["snapshot_id"]
    data = client.get(f"/api/plans/{snapshot_id}/heatmap").json()
    assert data["snapshot_id"] == snapshot_id
    assert data["cells"]
    assert all(len(cell["risk"]) == 49 for cell in data["cells"])
    assert all(level == 0 for cell in data["cells"] for level in cell["risk"])


def test_weather_cells_are_fetched_once(client, fakes):
    request = body()
    snapshot_id = client.post("/api/plans", request, format="json").json()["snapshot_id"]
    client.get(f"/api/plans/{snapshot_id}/heatmap")
    client.post("/api/plans", request, format="json")
    requested = fakes[1].requested
    assert len(requested) == len(set(requested))


def test_unknown_plan_has_expired(client):
    response = client.get("/api/plans/nope/heatmap")
    assert (response.status_code, response.json()["code"]) == (410, "plan_expired")


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"load_lb": -1}, "load_lb"),
        ({"spacing_miles": 15}, "spacing_miles"),
        ({"departure": "2020-01-01T00:00:00Z"}, "departure"),
        ({"origin": {"lat": 95, "lon": 0}}, "origin"),
        ({"destination": {"lat": 40, "lon": -100}}, "destination"),
    ],
)
def test_bad_input_names_the_field(client, changes, field):
    response = client.post("/api/plans", body(**changes), format="json")
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_input"
    assert field in response.json()["fields"]


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [(RequestRefused(), 422, "no_route"), (ProviderUnavailable(), 503, "service_unavailable")],
)
def test_routing_failures(client, fakes, failure, status, code):
    fakes[0].failure = failure
    response = client.post("/api/plans", body(), format="json")
    assert (response.status_code, response.json()["code"]) == (status, code)


def test_trip_past_the_forecast_is_rejected(client):
    departure = (timezone.now() + timedelta(days=20)).isoformat()
    response = client.post("/api/plans", body(departure=departure), format="json")
    assert (response.status_code, response.json()["code"]) == (422, "beyond_forecast")


@pytest.mark.parametrize("spacing", [10, 25, 50])
@pytest.mark.parametrize("minute", range(0, 60, 10))
def test_sample_storm_is_labelled_and_changes_the_recommendation(client, fakes, minute, spacing):
    departure = (timezone.now() + timedelta(hours=2)).replace(minute=minute)
    request = body(load_lb=20_000, departure=departure.isoformat(), spacing_miles=spacing)
    live = client.post("/api/plans", request, format="json").json()
    fakes[1].requested.clear()
    storm = client.post("/api/plans", request | {"sample_storm": True}, format="json").json()
    assert (live["weather_source"], storm["weather_source"]) == ("live", "sample_storm")
    assert live["recommended_route_id"] == "A"
    assert storm["recommended_route_id"] in {"B", "C"}
    fastest = next(route for route in storm["routes"] if route["id"] == "A")
    assert fastest["miles_by_risk"]["severe"] > 0

    heatmap = client.get(f"/api/plans/{storm['snapshot_id']}/heatmap").json()
    assert max(level for cell in heatmap["cells"] for level in cell["risk"]) >= 2
    assert fakes[1].requested == []  # No live weather was mixed in.


def test_sample_storm_does_not_leak_into_live_plans(client):
    request = body()
    client.post("/api/plans", request | {"sample_storm": True}, format="json")
    live = client.post("/api/plans", request, format="json").json()
    assert all(route["miles_by_risk"]["severe"] == 0 for route in live["routes"])


def test_forecast_request_stops_at_the_last_available_hour(client, fakes):
    # Open-Meteo rejects a whole request that goes past its last hour.
    midnight = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    departure = (midnight + timedelta(days=15)).isoformat()
    data = client.post("/api/plans", body(departure=departure), format="json").json()
    assert data["verdict"] == "recommended"
    assert fakes[1].last_hour == midnight + timedelta(days=16, hours=-1)

    # The slider runs past the forecast here. Those hours are unknown, not low.
    heatmap = client.get(f"/api/plans/{data['snapshot_id']}/heatmap").json()
    assert heatmap["cells"][0]["risk"][0] == 0
    assert heatmap["cells"][0]["risk"][48] is None


def test_long_trips_stay_within_the_weather_quota(client, fakes, monkeypatch):
    monkeypatch.setattr(services, "MAX_CHECKPOINT_CELLS", 8)
    data = client.post("/api/plans", body(spacing_miles=10), format="json").json()
    assert 0 < len(fakes[1].requested) <= 8
    assert data["verdict"] == "recommended"
    assert all(route["unknown_miles"] == 0 for route in data["routes"])

    heatmap = client.get(f"/api/plans/{data['snapshot_id']}/heatmap").json()
    assert all(cell["risk"][0] == 0 for cell in heatmap["cells"])


def test_an_incomplete_route_search_is_not_remembered_for_long(client, fakes, monkeypatch):
    kept = []
    monkeypatch.setattr(caches["routes"], "set", lambda key, value, ttl: kept.append(ttl))
    client.post("/api/plans", body(), format="json")
    monkeypatch.setattr(fakes[0], "direct", lambda *_: [FakeRouter._road(0, 2)])
    client.post("/api/plans", body(), format="json")
    assert kept == [services.ROUTES_TTL_S, services.INCOMPLETE_ROUTES_TTL_S]
