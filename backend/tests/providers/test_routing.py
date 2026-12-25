import pytest

from domain.routes import Point
from providers.geometry import Path, miles_along
from providers.http import ProviderUnavailable, RequestRefused
from providers.routers import RoutePath
from providers.routing import NoRouteFound, find_routes

ORIGIN, DESTINATION = Point(40, -100), Point(40, -96)


def road(bend, hours):
    points = (ORIGIN, Point(40 + bend, -98), DESTINATION)
    miles = miles_along(points)
    return RoutePath(Path(points, miles, tuple(hours * 3600 * m / miles[-1] for m in miles)))


class FakeRouter:
    def __init__(self, name, direct, detours=(), truck_aware=True):
        self.name, self.truck_aware = name, truck_aware
        self._direct, self._detours = direct, list(detours)

    def direct(self, origin, destination):
        if isinstance(self._direct, Exception):
            raise self._direct
        return list(self._direct)

    def via(self, origin, via, destination):
        if not self._detours:
            raise RequestRefused
        return self._detours.pop(0)


def test_uses_direct_routes_when_there_are_three():
    router = FakeRouter("a", [road(0, 5), road(1, 4), road(-1, 6)])
    search = find_routes(ORIGIN, DESTINATION, [router])
    assert [o.route.id for o in search.options] == ["A", "B", "C"]
    assert [o.route.duration_s / 3600 for o in search.options] == pytest.approx([4, 5, 6])


def test_fills_missing_routes_with_detours():
    router = FakeRouter("a", [road(0, 5)], [road(1, 6), road(-1, 6.5)])
    assert len(find_routes(ORIGIN, DESTINATION, [router]).options) == 3


def test_skips_near_duplicates_and_slow_detours():
    same_road, too_slow = road(0.001, 5), road(1, 7.6)
    router = FakeRouter("a", [road(0, 5), same_road], [too_slow, road(-1, 7)])
    durations = [
        o.route.duration_s / 3600 for o in find_routes(ORIGIN, DESTINATION, [router]).options
    ]
    assert durations == pytest.approx([5, 7])


@pytest.mark.parametrize("failure", [ProviderUnavailable(), RequestRefused()])
def test_falls_back_to_the_next_engine(failure):
    backup = FakeRouter("b", [road(0, 5), road(1, 5), road(-1, 5)], truck_aware=False)
    search = find_routes(ORIGIN, DESTINATION, [FakeRouter("a", failure), backup])
    assert (search.engine, search.truck_aware, len(search.options)) == ("b", False, 3)


def test_never_mixes_engines_and_prefers_the_first_on_a_tie():
    first = FakeRouter("a", [road(0, 5), road(1, 5)])
    second = FakeRouter("b", [road(0, 4), road(-1, 4)])
    search = find_routes(ORIGIN, DESTINATION, [first, second])
    assert (search.engine, len(search.options)) == ("a", 2)


def test_keeps_truck_routes_unless_cars_offer_all_three():
    truck = FakeRouter("truck", [road(0, 5)])
    two = FakeRouter("car", [road(0, 4), road(1, 4)], truck_aware=False)
    three = FakeRouter("car", [road(0, 4), road(1, 4), road(-1, 4)], truck_aware=False)
    assert find_routes(ORIGIN, DESTINATION, [truck, two]).engine == "truck"
    assert find_routes(ORIGIN, DESTINATION, [truck, three]).engine == "car"


def test_tells_no_road_apart_from_an_outage():
    down, refused = FakeRouter("a", ProviderUnavailable()), FakeRouter("b", RequestRefused())
    with pytest.raises(NoRouteFound):
        find_routes(ORIGIN, DESTINATION, [down, refused])
    with pytest.raises(ProviderUnavailable):
        find_routes(ORIGIN, DESTINATION, [down])
