"""Routes, and the checkpoints sampled along them."""

import math
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise

EARTH_RADIUS_MILES = 3958.8
MIN_FINAL_GAP_MILES = 0.05  # Avoids a duplicate checkpoint right before the destination.


@dataclass(frozen=True, slots=True)
class Point:
    lat: float
    lon: float


@dataclass(frozen=True, slots=True)
class Route:
    """A drivable route.

    `miles` and `elapsed_s` run from the origin to each point, so ETAs follow the real
    speed of each stretch instead of one average for the whole trip.
    """

    id: str
    points: tuple[Point, ...]
    miles: tuple[float, ...]
    elapsed_s: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.points) < 2:
            raise ValueError("A route needs at least two points")
        for totals in (self.miles, self.elapsed_s):
            if len(totals) != len(self.points):
                raise ValueError("Every route point needs a distance and an elapsed time")
            if totals[0] != 0 or any(b < a for a, b in pairwise(totals)):
                raise ValueError("Distance and elapsed time must start at 0 and never decrease")
        if self.distance_miles <= 0:
            raise ValueError("Route distance must be positive")

    @property
    def distance_miles(self) -> float:
        return self.miles[-1]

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


def position_at(
    points: Sequence[Point], miles: Sequence[float], seconds: Sequence[float], mile: float
) -> tuple[Point, float]:
    """The place and running time at a mile, between the two nearest points."""
    i = min(max(bisect_right(miles, mile) - 1, 0), len(miles) - 2)
    gap = miles[i + 1] - miles[i]
    share = min((mile - miles[i]) / gap, 1.0) if gap > 0 else 1.0
    a, b = points[i], points[i + 1]
    point = Point(a.lat + (b.lat - a.lat) * share, a.lon + (b.lon - a.lon) * share)
    return point, seconds[i] + (seconds[i + 1] - seconds[i]) * share


def sample_checkpoints(
    route: Route, departure: datetime, spacing_miles: float
) -> tuple[Checkpoint, ...]:
    """Place checkpoints at the origin, every `spacing_miles`, and the destination."""
    if spacing_miles <= 0:
        raise ValueError("Checkpoint spacing must be positive")

    miles = _checkpoint_miles(route.distance_miles, spacing_miles)
    covered = _miles_covered(miles)

    checkpoints = []
    for mile, miles_covered in zip(miles, covered, strict=True):
        point, elapsed_s = position_at(route.points, route.miles, route.elapsed_s, mile)
        eta = departure + timedelta(seconds=elapsed_s)
        checkpoints.append(Checkpoint(point, mile, eta, miles_covered))
    return tuple(checkpoints)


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
