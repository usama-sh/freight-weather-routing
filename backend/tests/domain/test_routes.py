from datetime import UTC, datetime, timedelta

import pytest

from domain.routes import Point, Route, haversine_miles, sample_checkpoints

DEPARTURE = datetime(2026, 12, 26, 14, tzinfo=UTC)


def straight_route(miles, hours=2.0):
    return Route("r", (Point(40, -100), Point(40, -99)), (0, hours * 3600), miles)


def test_haversine_matches_a_known_distance():
    chicago, dallas = Point(41.8781, -87.6298), Point(32.7767, -96.7970)
    assert haversine_miles(chicago, dallas) == pytest.approx(803, abs=3)


@pytest.mark.parametrize(
    ("total", "spacing", "expected"),
    [
        (100, 25, [0, 25, 50, 75, 100]),
        (110, 50, [0, 50, 100, 110]),
        (5, 10, [0, 5]),
    ],
)
def test_checkpoints_include_both_ends_without_duplicates(total, spacing, expected):
    checkpoints = sample_checkpoints(straight_route(total), DEPARTURE, spacing)
    assert [c.mile for c in checkpoints] == pytest.approx(expected)


@pytest.mark.parametrize("spacing", [10, 25, 50])
def test_covered_miles_add_up_to_the_route(spacing):
    checkpoints = sample_checkpoints(straight_route(967.3), DEPARTURE, spacing)
    assert sum(c.miles_covered for c in checkpoints) == pytest.approx(967.3)


def test_each_checkpoint_covers_half_of_each_neighbouring_gap():
    checkpoints = sample_checkpoints(straight_route(110), DEPARTURE, 50)
    assert [c.miles_covered for c in checkpoints] == pytest.approx([25, 50, 30, 5])


def test_eta_follows_the_speed_of_each_stretch():
    # Two equal halves: the first takes 3 hours, the second takes 1.
    points = (Point(40, -100), Point(40, -99), Point(40, -98))
    route = Route("r", points, (0, 3 * 3600, 4 * 3600), 100)
    checkpoints = sample_checkpoints(route, DEPARTURE, 25)
    hours = [(c.eta - DEPARTURE) / timedelta(hours=1) for c in checkpoints]
    assert hours == pytest.approx([0, 1.5, 3, 3.5, 4])


def test_positions_lie_on_the_route():
    checkpoints = sample_checkpoints(straight_route(100), DEPARTURE, 50)
    assert checkpoints[0].point == Point(40, -100)
    assert checkpoints[1].point.lon == pytest.approx(-99.5)
    assert checkpoints[-1].point == Point(40, -99)


def test_repeated_points_are_handled():
    points = (Point(40, -100), Point(40, -100), Point(40, -99), Point(40, -99))
    checkpoints = sample_checkpoints(Route("r", points, (0, 0, 60, 60), 50), DEPARTURE, 25)
    assert checkpoints[-1].point == Point(40, -99)
    assert checkpoints[-1].eta == DEPARTURE + timedelta(seconds=60)


@pytest.mark.parametrize(
    ("points", "elapsed", "miles"),
    [
        ((Point(0, 0),), (0,), 1),
        ((Point(0, 0), Point(0, 1)), (0,), 1),
        ((Point(0, 0), Point(0, 1)), (5, 6), 1),
        ((Point(0, 0), Point(0, 1), Point(0, 2)), (0, 9, 8), 1),
        ((Point(0, 0), Point(0, 1)), (0, 1), 0),
    ],
)
def test_invalid_routes_are_rejected(points, elapsed, miles):
    with pytest.raises(ValueError):
        Route("r", points, elapsed, miles)


def test_route_that_never_moves_is_rejected():
    route = Route("r", (Point(1, 1), Point(1, 1)), (0, 1), 1)
    with pytest.raises(ValueError):
        sample_checkpoints(route, DEPARTURE, 10)
