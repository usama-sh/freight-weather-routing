from datetime import UTC, datetime

import pytest

from domain.forecast import ForecastSnapshot, HourlyForecast, cell_for
from domain.planning import Trip, Verdict, plan_trip
from domain.risk import RiskLevel
from domain.routes import Point, Route, sample_checkpoints

DEPARTURE = datetime(2026, 12, 26, 14, tzinfo=UTC)
CALM, MODERATE, HIGH, SEVERE, NO_TRAVEL = 10, 30, 40, 50, 60


def make_route(route_id, lat, hours=2.0):
    """100 miles along one latitude, with checkpoints at 0, 50 and 100 miles."""
    points = (Point(lat, -100), Point(lat, -99), Point(lat, -98))
    return Route(route_id, points, (0, 50, 100), (0, hours * 1800, hours * 3600))


def hourly(winds):
    zeros = (0.0,) * len(winds)
    return HourlyForecast(DEPARTURE, tuple(winds), zeros, zeros)


def plan(routes, load_lb=0):
    """`routes` maps an id to (wind at each checkpoint, hours). None means no forecast."""
    built, cells = [], {}
    for index, (route_id, (winds, hours)) in enumerate(routes.items()):
        route = make_route(route_id, 30 + index, hours)
        built.append(route)
        for point, wind in zip(route.points, winds, strict=True):
            if wind is not None:
                cells[cell_for(point)] = hourly([wind] * 24)
    snapshot = ForecastSnapshot("snap-1", cells)
    return plan_trip(Trip(DEPARTURE, load_lb, 50), built, snapshot)


def ids(result):
    return [scored.route.id for scored in result.ranked]


def test_fewest_severe_miles_beats_everything_below_it():
    result = plan({"fast": ((CALM, SEVERE, CALM), 1), "slow": ((HIGH, HIGH, HIGH), 9)})
    assert ids(result) == ["slow", "fast"]


def test_then_fewest_high_miles():
    result = plan({"fast": ((CALM, HIGH, CALM), 1), "slow": ((MODERATE,) * 3, 9)})
    assert ids(result) == ["slow", "fast"]


def test_then_lowest_average_risk():
    result = plan({"fast": ((MODERATE,) * 3, 1), "slow": ((CALM, MODERATE, CALM), 9)})
    assert ids(result) == ["slow", "fast"]


def moderate_start(route_id, miles, hours):
    """5 Moderate miles, then calm. Longer routes therefore have a lower average risk."""
    points = (Point(30, -100), Point(30, -99.9), Point(30, -98))
    return Route(route_id, points, (0, 10, miles), (0, 60, hours * 3600))


def test_detour_does_not_win_by_diluting_the_average():
    routes = [moderate_start("detour", 350, 6), moderate_start("direct", 290, 5)]
    cells = {}
    for route in routes:
        for c in sample_checkpoints(route, DEPARTURE, 10):
            cells[cell_for(c.point)] = hourly([CALM] * 24)
    cells[cell_for(routes[0].points[0])] = hourly([MODERATE] * 24)
    result = plan_trip(Trip(DEPARTURE, 0, 10), routes, ForecastSnapshot("s", cells))

    averages = {scored.route.id: scored.average_risk for scored in result.ranked}
    assert averages["detour"] < averages["direct"]
    assert ids(result) == ["direct", "detour"]


def test_then_shortest_travel_time():
    result = plan({"slow": ((CALM,) * 3, 9), "fast": ((CALM,) * 3, 1)})
    assert ids(result) == ["fast", "slow"]
    assert result.recommended.route.id == "fast"


def test_no_travel_route_loses_to_a_fully_severe_one():
    result = plan({"blocked": ((NO_TRAVEL, CALM, CALM), 1), "rough": ((SEVERE,) * 3, 9)})
    assert ids(result) == ["rough", "blocked"]
    assert result.verdict is Verdict.RECOMMENDED


def test_do_not_depart_when_every_route_is_blocked():
    result = plan({"a": ((NO_TRAVEL, CALM, CALM), 1), "b": ((CALM, NO_TRAVEL, CALM), 1)})
    assert result.verdict is Verdict.DO_NOT_DEPART
    assert result.recommended is None
    assert ids(result) == ["a", "b"]  # 25 blocked miles before 50.


def test_missing_weather_is_unknown_and_never_recommended():
    result = plan({"gap": ((CALM, None, CALM), 1), "rough": ((SEVERE,) * 3, 9)})
    gap = result.ranked[1]
    assert result.recommended.route.id == "rough"
    assert gap.unknown_miles == pytest.approx(50)
    assert gap.miles_at(RiskLevel.LOW) == pytest.approx(50)


def test_not_enough_data_when_the_only_open_route_has_gaps():
    result = plan({"gap": ((CALM, None, CALM), 1), "blocked": ((NO_TRAVEL,) * 3, 1)})
    assert result.verdict is Verdict.NOT_ENOUGH_DATA
    assert result.recommended is None


def test_route_with_no_weather_at_all():
    result = plan({"dark": ((None,) * 3, 1)})
    assert result.verdict is Verdict.NOT_ENOUGH_DATA
    assert result.ranked[0].average_risk is None


def test_average_risk_is_weighted_by_miles():
    # Low for 25 miles, Severe for 50, Low for 25: 3 * 50 / 100.
    result = plan({"r": ((CALM, SEVERE, CALM), 1)})
    assert result.ranked[0].average_risk == pytest.approx(1.5)


def test_load_can_change_the_recommendation():
    routes = {"windy": ((SEVERE, CALM, CALM), 1), "steady": ((SEVERE, HIGH, HIGH), 1)}
    assert plan(routes, load_lb=30_000).recommended.route.id == "windy"
    assert plan(routes, load_lb=30_001).verdict is Verdict.DO_NOT_DEPART


def test_risk_uses_weather_at_arrival_not_departure():
    route = make_route("r", 30, hours=4)
    # Calm at departure; the storm covers the destination from hour 4 onwards.
    storm = hourly([CALM] * 4 + [SEVERE] * 4)
    calm = hourly([CALM] * 8)
    cells = {cell_for(p): calm for p in route.points[:2]} | {cell_for(route.points[2]): storm}
    result = plan_trip(Trip(DEPARTURE, 0, 50), [route], ForecastSnapshot("s", cells))
    levels = [c.risk.level for c in result.ranked[0].checkpoints]
    assert levels == [RiskLevel.LOW, RiskLevel.LOW, RiskLevel.SEVERE]


def test_plan_records_its_snapshot():
    assert plan({"r": ((CALM,) * 3, 1)}).snapshot_id == "snap-1"


def test_plan_needs_a_route():
    with pytest.raises(ValueError):
        plan({})


@pytest.mark.parametrize(
    ("departure", "load_lb", "spacing"),
    [(datetime(2026, 12, 26), 0, 10), (DEPARTURE, -1, 10), (DEPARTURE, 0, 15)],
)
def test_invalid_trips_are_rejected(departure, load_lb, spacing):
    with pytest.raises(ValueError):
        Trip(departure, load_lb, spacing)
