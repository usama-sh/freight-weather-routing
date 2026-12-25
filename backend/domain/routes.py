"""Routes, and the checkpoints sampled along them."""

import math
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import accumulate, pairwise

EARTH_RADIUS_MILES = 3958.8
MIN_FINAL_GAP_MILES = 0.05  # Avoids a duplicate checkpoint right before the destination.


@dataclass(frozen=True, slots=True)
class Point:
    lat: float
    lon: float


@dataclass(frozen=True, slots=True)
class Route:
    """A drivable route.

    `elapsed_s` holds the driving time from the origin to each point, so ETAs follow
    the real speed of each stretch instead of one average for the whole trip.
    """

    id: str
    points: tuple[Point, ...]
    elapsed_s: tuple[float, ...]
    distance_miles: float

    def __post_init__(self) -> None:
        if len(self.points) < 2:
            raise ValueError("A route needs at least two points")
        if len(self.points) != len(self.elapsed_s):
            raise ValueError("Every route point needs an elapsed time")
        if self.elapsed_s[0] != 0 or any(b < a for a, b in pairwise(self.elapsed_s)):
            raise ValueError("Elapsed time must start at 0 and never decrease")
        if self.distance_miles <= 0:
            raise ValueError("Route distance must be positive")

    @property
    def duration_s(self) -> float:
        return self.elapsed_s[-1]


@dataclass(frozen=True, slots=True)
class Checkpoint:
    point: Point
    mile: float
    eta: datetime
    miles_covered: float  # The stretch of route this checkpoint's weather stands for.


def haversine_miles(a: Point, b: Point) -> float:
    lat_a, lat_b = math.radians(a.lat), math.radians(b.lat)
    half_dlat = (lat_b - lat_a) / 2
    half_dlon = math.radians(b.lon - a.lon) / 2
    h = math.sin(half_dlat) ** 2 + math.cos(lat_a) * math.cos(lat_b) * math.sin(half_dlon) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(h))


def sample_checkpoints(
    route: Route, departure: datetime, spacing_miles: float
) -> tuple[Checkpoint, ...]:
    """Place checkpoints at the origin, every `spacing_miles`, and the destination."""
    if spacing_miles <= 0:
        raise ValueError("Checkpoint spacing must be positive")

    point_miles = _miles_at_points(route)
    miles = _checkpoint_miles(route.distance_miles, spacing_miles)
    covered = _miles_covered(miles)

    checkpoints = []
    for mile, miles_covered in zip(miles, covered, strict=True):
        point, elapsed_s = _position_at(route, point_miles, mile)
        eta = departure + timedelta(seconds=elapsed_s)
        checkpoints.append(Checkpoint(point, mile, eta, miles_covered))
    return tuple(checkpoints)


def _miles_at_points(route: Route) -> list[float]:
    """Distance from the origin to each point, scaled to the router's own total."""
    raw = list(accumulate((haversine_miles(a, b) for a, b in pairwise(route.points)), initial=0.0))
    if raw[-1] == 0:
        raise ValueError("Route points must not all be the same place")
    scale = route.distance_miles / raw[-1]
    return [mile * scale for mile in raw]


def _checkpoint_miles(total: float, spacing: float) -> list[float]:
    miles = [0.0]
    step = 1
    while step * spacing < total - MIN_FINAL_GAP_MILES:
        miles.append(step * spacing)
        step += 1
    return [*miles, total]


def _miles_covered(miles: list[float]) -> list[float]:
    """Split each gap halfway between its two checkpoints, so the parts sum to the route."""
    edges = [miles[0], *((a + b) / 2 for a, b in pairwise(miles)), miles[-1]]
    return [end - start for start, end in pairwise(edges)]


def _position_at(route: Route, point_miles: list[float], mile: float) -> tuple[Point, float]:
    after = min(max(bisect_left(point_miles, mile), 1), len(point_miles) - 1)
    before = after - 1
    gap = point_miles[after] - point_miles[before]
    share = min((mile - point_miles[before]) / gap, 1.0) if gap > 0 else 0.0

    start, end = route.points[before], route.points[after]
    point = Point(
        lat=start.lat + (end.lat - start.lat) * share,
        lon=start.lon + (end.lon - start.lon) * share,
    )
    elapsed = route.elapsed_s[before]
    elapsed += (route.elapsed_s[after] - elapsed) * share
    return point, elapsed
