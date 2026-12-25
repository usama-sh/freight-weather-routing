"""Find three clearly different routes, whatever the engines return on their own."""

import logging
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from domain.routes import Point, Route
from providers.geometry import overlap
from providers.http import ProviderUnavailable, RequestRefused
from providers.routers import RoutePath, Router

logger = logging.getLogger(__name__)

WANTED_ROUTES = 3
MAX_OVERLAP = 0.7  # Routes sharing more road than this count as the same choice.
MAX_TIME_RATIO = 1.5  # Drop detours that take over 1.5 times the fastest route.
# How far to push the trip's midpoint sideways, as a share of trip length.
DETOUR_ROUNDS = ((0.15, -0.15), (0.25, -0.25))


class NoRouteFound(Exception):
    """The engines answered, but there is no drivable route."""


@dataclass(frozen=True, slots=True)
class RouteOption:
    route: Route
    highways: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RouteSearch:
    options: tuple[RouteOption, ...]  # Fastest first.
    engine: str
    truck_aware: bool


def find_routes(origin: Point, destination: Point, routers: Sequence[Router]) -> RouteSearch:
    """All options come from one engine, because truck and car ETAs are not comparable.

    A later engine only replaces an earlier one if it finds all the routes we want.
    """
    best: tuple[Router, list[RoutePath]] | None = None
    refused = False
    for router in routers:
        try:
            found = _distinct_routes(router, origin, destination)
        except RequestRefused as error:
            logger.warning("%s refused the trip: %s", router.name, error)
            refused = True
            continue
        except ProviderUnavailable as error:
            logger.warning("Routing with %s failed: %s", router.name, error)
            continue
        if best is None or len(found) == WANTED_ROUTES:
            best = router, found
        if len(found) == WANTED_ROUTES:
            break

    if best is None:
        if refused:
            raise NoRouteFound
        raise ProviderUnavailable("No routing service is available")
    router, found = best
    found.sort(key=_duration)
    options = tuple(_option(letter, r) for letter, r in zip("ABC", found, strict=False))
    return RouteSearch(options, router.name, router.truck_aware)


def _distinct_routes(router: Router, origin: Point, destination: Point) -> list[RoutePath]:
    chosen: list[RoutePath] = []
    _add_distinct(chosen, router.direct(origin, destination))
    for offsets in DETOUR_ROUNDS:
        if len(chosen) >= WANTED_ROUTES:
            break
        _add_distinct(chosen, _detours(router, origin, destination, offsets))
    return chosen


def _add_distinct(chosen: list[RoutePath], candidates: list[RoutePath]) -> None:
    for candidate in sorted(candidates, key=_duration):
        if len(chosen) >= WANTED_ROUTES:
            return
        too_slow = chosen and _duration(candidate) > MAX_TIME_RATIO * min(map(_duration, chosen))
        if not too_slow and all(overlap(candidate.path, c.path) <= MAX_OVERLAP for c in chosen):
            chosen.append(candidate)


def _detours(
    router: Router, origin: Point, destination: Point, offsets: tuple[float, ...]
) -> list[RoutePath]:
    def attempt(offset: float) -> RoutePath | None:
        try:
            return router.via(origin, detour_point(origin, destination, offset), destination)
        except (ProviderUnavailable, RequestRefused) as error:
            logger.info("Detour with %s failed: %s", router.name, error)
            return None

    with ThreadPoolExecutor(len(offsets)) as pool:
        return [found for found in pool.map(attempt, offsets) if found]


def detour_point(origin: Point, destination: Point, offset: float) -> Point:
    lat_change, lon_change = destination.lat - origin.lat, destination.lon - origin.lon
    return Point(
        (origin.lat + destination.lat) / 2 - lon_change * offset,
        (origin.lon + destination.lon) / 2 + lat_change * offset,
    )


def _duration(found: RoutePath) -> float:
    return found.path.seconds[-1]


def _option(route_id: str, found: RoutePath) -> RouteOption:
    path = found.path
    highways = tuple(name for name, _ in found.highway_miles.most_common(2))
    return RouteOption(Route(route_id, path.points, path.seconds, path.miles[-1]), highways)
