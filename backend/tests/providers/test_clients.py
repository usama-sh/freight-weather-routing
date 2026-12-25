"""Adapters against recorded response shapes, with no network."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import pairwise

import httpx
import pytest

from domain.routes import Point
from providers import routers
from providers.http import Pacer, ProviderUnavailable, RequestRefused
from providers.open_meteo import OpenMeteo
from providers.photon import Photon
from providers.routers import OsrmRouter, ValhallaRouter

START = datetime(2026, 12, 26, 14, tzinfo=UTC)
A, B = Point(38.5, -120.2), Point(43.252, -126.453)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(routers, "SECONDS_BETWEEN_REQUESTS", 0)


def test_pacer_spaces_out_parallel_requests():
    pacer, sent = Pacer(0.05), []

    def send(_):
        pacer.wait()
        sent.append(time.monotonic())

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(send, range(3)))
    assert all(later - earlier >= 0.045 for earlier, later in pairwise(sorted(sent)))


def encode(points):
    """Polyline with precision 6, the inverse of the decoder under test."""
    out, previous = "", (0, 0)
    for point in points:
        current = (round(point.lat * 1e6), round(point.lon * 1e6))
        for now, before in zip(current, previous, strict=True):
            value = (now - before) << 1
            value = ~value if now < before else value
            while value >= 0x20:
                out += chr((0x20 | (value & 0x1F)) + 63)
                value >>= 5
            out += chr(value + 63)
        previous = current
    return out


def use(adapter, handler):
    adapter._client = httpx.Client(transport=httpx.MockTransport(handler))
    return adapter


def respond(body, status=200):
    return lambda request: httpx.Response(status, json=body)


SHAPE = encode([Point(40, -100), Point(40, -99), Point(40, -98)])


def test_valhalla_times_follow_each_maneuver():
    maneuvers = [
        {
            "begin_shape_index": 0,
            "end_shape_index": 1,
            "time": 7200,
            "length": 53,
            "street_names": ["Lincoln Highway", "I 80 West"],
        },
        {
            "begin_shape_index": 1,
            "end_shape_index": 2,
            "time": 3600,
            "length": 53,
            "street_names": ["US 6"],
        },
        {"begin_shape_index": 2, "end_shape_index": 2, "time": 0, "length": 0},
    ]
    leg = {"shape": SHAPE, "maneuvers": maneuvers, "summary": {"length": 106, "time": 10800}}
    trip = {"legs": [leg]}
    router = use(ValhallaRouter(), respond({"trip": trip, "alternates": [{"trip": trip}]}))
    routes = router.direct(A, B)
    assert len(routes) == 2
    assert routes[0].path.seconds == pytest.approx((0, 7200, 10800))
    assert routes[0].path.miles == pytest.approx((0, 53, 106))
    assert routes[0].highway_miles == {"I-80": 53, "US-6": 53}


def test_valhalla_query_has_no_plus_encoded_spaces():
    urls = []

    def handler(request):
        urls.append(str(request.url))
        return httpx.Response(400, json={})

    with pytest.raises(RequestRefused):
        use(ValhallaRouter(), handler).direct(A, B)
    assert "+" not in urls[0]


def valhalla_leg(*points):
    maneuver = {"begin_shape_index": 0, "end_shape_index": len(points) - 1, "time": 60, "length": 9}
    summary = {"length": 9, "time": 60}
    return {"shape": encode(points), "maneuvers": [maneuver], "summary": summary}


def count_valhalla_detour_requests(origin, via, destination):
    queries = []

    def handler(request):
        places = json.loads(request.url.params["json"])["locations"]
        queries.append(places)
        points = [Point(p["lat"], p["lon"]) for p in places]
        legs = [valhalla_leg(a, b) for a, b in pairwise(points)]
        return httpx.Response(200, json={"trip": {"legs": legs}})

    path = use(ValhallaRouter(), handler).via(origin, via, destination).path
    assert (path.points[0], path.points[-1]) == (origin, destination)
    return len(queries)


def test_valhalla_splits_only_detours_over_the_server_limit():
    assert count_valhalla_detour_requests(Point(40, -100), Point(41, -98), Point(40, -96)) == 1
    assert count_valhalla_detour_requests(Point(40, -100), Point(41, -90), Point(40, -80)) == 2


@pytest.mark.parametrize(("limited", "succeeds"), [(1, True), (2, False)])
def test_valhalla_retries_once_when_rate_limited(monkeypatch, limited, succeeds):
    monkeypatch.setattr(ValhallaRouter, "seconds_after_rate_limit", 0)
    answers = [httpx.Response(429)] * limited
    answers.append(httpx.Response(200, json={"trip": {"legs": [valhalla_leg(A, B)]}}))
    router = use(ValhallaRouter(), lambda request: answers.pop(0))
    if succeeds:
        assert len(router.direct(A, B)) == 1
    else:
        with pytest.raises(ProviderUnavailable):
            router.direct(A, B)


def test_osrm_uses_segment_durations_scaled_to_the_total():
    route = {
        "geometry": SHAPE,
        "distance": 160934.4,
        "duration": 4400,
        "legs": [{"distance": 160934.4, "annotation": {"duration": [1000, 3000]}}],
    }
    path = use(OsrmRouter(), respond({"routes": [route]})).direct(A, B)[0].path
    assert path.miles[-1] == pytest.approx(100)
    assert path.seconds == pytest.approx((0, 1100, 4400))


@pytest.mark.parametrize(
    ("status", "error"),
    [(400, RequestRefused), (429, ProviderUnavailable), (503, ProviderUnavailable)],
)
def test_http_errors_are_classified(status, error):
    with pytest.raises(error):
        use(OsrmRouter(), respond({}, status)).direct(A, B)


def test_unexpected_body_counts_as_an_outage():
    with pytest.raises(ProviderUnavailable):
        use(ValhallaRouter(), respond({"surprise": 1})).direct(A, B)


def place(wind):
    return {
        "hourly": {
            "time": ["2026-12-26T14:00", "2026-12-26T15:00"],
            "wind_speed_10m": [wind, wind],
            "rain": [0.1, None],
            "showers": [0.2, 0.1],
            "snowfall": [0, 0],
        }
    }


def test_weather_adds_showers_to_rain_and_keeps_gaps():
    forecast = use(OpenMeteo(), respond(place(5))).fetch([(400, -1000)], START, 2)[(400, -1000)]
    assert forecast.start == START
    assert forecast.rain_in == (pytest.approx(0.3), None)


def test_weather_batches_match_cells_and_failed_batches_are_left_out():
    def handler(request):
        lats = request.url.params["latitude"].split(",")
        assert len(lats) <= 50
        if "10.0" in lats:
            return httpx.Response(503)
        return httpx.Response(200, json=[place(float(lat)) for lat in lats])

    cells = [(100 + i, -1000) for i in range(120)]
    found = use(OpenMeteo(), handler).fetch(cells, START, 2)
    assert set(found) == set(cells[50:])
    assert all(found[cell].wind_mph[0] == cell[0] / 10 for cell in found)


def test_rate_limited_weather_is_not_retried():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429)

    assert use(OpenMeteo(), handler).fetch([(400, -1000)], START, 2) == {}
    assert len(calls) == 1


def test_photon_keeps_unique_us_places():
    def feature(name, country):
        properties = {"name": name, "state": "Texas", "countrycode": country}
        return {"properties": properties, "geometry": {"coordinates": [-96.8, 32.8]}}

    body = {"features": [feature("Dallas", "US"), feature("Dallas", "US"), feature("Juarez", "MX")]}
    places = use(Photon(), respond(json.loads(json.dumps(body)))).search("dal")
    assert [(p.label, p.point) for p in places] == [("Dallas, Texas", Point(32.8, -96.8))]
