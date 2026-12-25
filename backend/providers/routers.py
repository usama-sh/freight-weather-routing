"""The two routing engines, behind one interface."""

import json
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from itertools import accumulate
from typing import Any, Protocol

from domain.routes import Point, haversine_miles
from providers.geometry import Path, decode_polyline, join, miles_along, trim_spur
from providers.http import Pacer, ProviderUnavailable, RateLimited, get_json, new_client

METERS_PER_MILE = 1609.344
SECONDS_BETWEEN_REQUESTS = 1.0  # The public servers allow one request per second.
DETOUR_SEARCH_METERS = 100_000
HIGHWAY = re.compile(r"\b(I|US|[A-Z]{2}) (\d+)\b")


@dataclass(frozen=True, slots=True)
class RoutePath:
    path: Path
    highway_miles: Counter[str] = field(default_factory=Counter)


class Router(Protocol):
    name: str
    truck_aware: bool

    def direct(self, origin: Point, destination: Point) -> list[RoutePath]: ...

    def via(self, origin: Point, via: Point, destination: Point) -> RoutePath: ...


class ValhallaRouter:
    """Truck routing on the public FOSSGIS server.

    The server is shared and free, so requests are spaced out and kept to a minimum.
    """

    name = "valhalla"
    truck_aware = True
    url = "https://valhalla1.openstreetmap.de/route"
    max_straight_miles = 1_500_000 / METERS_PER_MILE  # Per request, stop to stop.
    seconds_after_rate_limit = 1.5

    def __init__(self) -> None:
        self._client = new_client(timeout_s=15)
        self._pacer = Pacer(SECONDS_BETWEEN_REQUESTS)

    def direct(self, origin: Point, destination: Point) -> list[RoutePath]:
        trips = self._route([_location(origin), _location(destination)], alternates=2)
        return [legs[0] for legs in trips]

    def via(self, origin: Point, via: Point, destination: Point) -> RoutePath:
        start, end = _location(origin), _location(destination)
        # Snap the detour point to a trunk road or motorway, even if it is far away.
        stop = {
            **_location(via),
            "search_filter": {"min_road_class": "trunk"},
            "search_cutoff": DETOUR_SEARCH_METERS,
        }

        straight = haversine_miles(origin, via) + haversine_miles(via, destination)
        if straight < self.max_straight_miles:
            first, second = self._route([start, stop, end])[0]
        else:
            first = self._route([start, stop])[0][0]
            second = self._route([_location(first.path.points[-1]), end])[0][0]

        path = trim_spur(join(first.path, second.path), first.path.miles[-1])
        return RoutePath(path, first.highway_miles + second.highway_miles)

    def _route(self, locations: list[dict[str, Any]], alternates: int = 0) -> list[list[RoutePath]]:
        """Each trip is a list of legs, one between each pair of locations."""
        query = {
            "locations": locations,
            "costing": "truck",
            "units": "miles",
            "alternates": alternates,
        }
        # No spaces: httpx encodes them as "+", which Valhalla fails to parse.
        params = {"json": json.dumps(query, separators=(",", ":"))}
        try:
            data = self._get(params)
        except RateLimited:
            time.sleep(self.seconds_after_rate_limit)
            data = self._get(params)
        try:
            trips = [data["trip"], *(a["trip"] for a in data.get("alternates", []))]
            return [[_parse_valhalla_leg(leg) for leg in trip["legs"]] for trip in trips]
        except (LookupError, TypeError, ValueError) as error:
            raise ProviderUnavailable("Unexpected response from Valhalla") from error

    def _get(self, params: dict[str, str]) -> Any:
        self._pacer.wait()
        return get_json(self._client, self.url, params)


class OsrmRouter:
    """Car routing on the public OSRM demo server. Used when Valhalla cannot help."""

    name = "osrm"
    truck_aware = False
    base_url = "https://router.project-osrm.org"

    def __init__(self) -> None:
        self._client = new_client(timeout_s=25)
        self._pacer = Pacer(SECONDS_BETWEEN_REQUESTS)

    def direct(self, origin: Point, destination: Point) -> list[RoutePath]:
        return [RoutePath(path) for path, _ in self._route([origin, destination], alternatives="3")]

    def via(self, origin: Point, via: Point, destination: Point) -> RoutePath:
        path, via_mile = self._route([origin, via, destination], alternatives="false")[0]
        return RoutePath(trim_spur(path, via_mile))

    def _route(self, points: list[Point], alternatives: str) -> list[tuple[Path, float]]:
        coordinates = ";".join(f"{p.lon:.6f},{p.lat:.6f}" for p in points)
        self._pacer.wait()
        data = get_json(
            self._client,
            f"{self.base_url}/route/v1/driving/{coordinates}",
            {
                "alternatives": alternatives,
                "overview": "full",
                "geometries": "polyline6",
                "annotations": "duration",
                "continue_straight": "true",
            },
        )
        try:
            return [_parse_osrm(route) for route in data["routes"]]
        except (LookupError, TypeError, ValueError) as error:
            raise ProviderUnavailable("Unexpected response from OSRM") from error


def _location(point: Point) -> dict[str, float]:
    return {"lat": round(point.lat, 6), "lon": round(point.lon, 6)}


def _parse_valhalla_leg(leg: dict[str, Any]) -> RoutePath:
    points = decode_polyline(leg["shape"], precision=6)
    raw = miles_along(points)

    # Valhalla times each maneuver, so spread its time over the points it covers.
    seconds = [0.0] * len(points)
    clock = 0.0
    highway_miles: Counter[str] = Counter()
    for maneuver in leg["maneuvers"]:
        start, end = maneuver["begin_shape_index"], maneuver["end_shape_index"]
        length = raw[end] - raw[start]
        for i in range(start + 1, end + 1):
            share = (raw[i] - raw[start]) / length if length > 0 else 1.0
            seconds[i] = clock + maneuver["time"] * share
        clock += maneuver["time"]
        if match := HIGHWAY.search("; ".join(maneuver.get("street_names", []))):
            highway_miles["-".join(match.groups())] += maneuver["length"]

    return RoutePath(
        Path(
            points,
            _scaled(raw, leg["summary"]["length"]),
            _scaled(seconds, leg["summary"]["time"]),
        ),
        highway_miles,
    )


def _parse_osrm(route: dict[str, Any]) -> tuple[Path, float]:
    points = decode_polyline(route["geometry"], precision=6)
    raw = miles_along(points)
    durations = [d for leg in route["legs"] for d in leg["annotation"]["duration"]]
    # Annotations match the points one to one. If they ever do not, assume even speed.
    seconds = (
        tuple(accumulate(durations, initial=0.0)) if len(durations) == len(points) - 1 else raw
    )
    path = Path(
        points,
        _scaled(raw, route["distance"] / METERS_PER_MILE),
        _scaled(seconds, route["duration"]),
    )
    return path, route["legs"][0]["distance"] / METERS_PER_MILE


def _scaled(values: list[float] | tuple[float, ...], total: float) -> tuple[float, ...]:
    """Stretch running totals to match the engine's own total."""
    if values[-1] <= 0:
        raise ValueError("Route has no length or duration")
    return tuple(value * total / values[-1] for value in values)
