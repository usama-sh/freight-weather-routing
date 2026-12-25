"""Path helpers for turning router responses into clean routes."""

from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import accumulate, pairwise

from domain.routes import Point, haversine_miles

MAX_SPUR_MILES = 100.0
SPUR_SAMPLE_MILES = 0.05
SPUR_CELLS_PER_DEGREE = 500  # Cells wider than SAME_ROAD_MILES.
SAME_ROAD_MILES = 0.07  # Wide enough to match opposite sides of a divided highway.
OVERLAP_SAMPLE_MILES = 2.0
OVERLAP_CELLS_PER_DEGREE = 50  # Cells of about 1.4 miles.


@dataclass(frozen=True, slots=True)
class Path:
    """Points with the miles and seconds from the start to each one."""

    points: tuple[Point, ...]
    miles: tuple[float, ...]
    seconds: tuple[float, ...]


def decode_polyline(encoded: str, precision: int) -> tuple[Point, ...]:
    factor = 10**precision
    values = _decode_values(encoded)
    points, lat, lon = [], 0, 0
    for lat_change, lon_change in zip(values, values, strict=True):
        lat += lat_change
        lon += lon_change
        points.append(Point(lat / factor, lon / factor))
    return tuple(points)


def _decode_values(encoded: str) -> Iterator[int]:
    value = shift = 0
    for char in encoded:
        chunk = ord(char) - 63
        value |= (chunk & 0x1F) << shift
        shift += 5
        if chunk < 0x20:
            yield ~(value >> 1) if value & 1 else value >> 1
            value = shift = 0


def miles_along(points: Sequence[Point]) -> tuple[float, ...]:
    return tuple(accumulate((haversine_miles(a, b) for a, b in pairwise(points)), initial=0.0))


def join(first: Path, second: Path) -> Path:
    return Path(
        first.points + second.points[1:],
        first.miles + tuple(first.miles[-1] + m for m in second.miles[1:]),
        first.seconds + tuple(first.seconds[-1] + s for s in second.seconds[1:]),
    )


def trim_spur(path: Path, via_mile: float) -> Path:
    """Remove an out-and-back around a detour point.

    A detour point rarely sits exactly on the best road, so the router may drive to it
    and return the same way. Those miles would distort distance, ETA and risk.
    """
    before = _samples(path, max(via_mile - MAX_SPUR_MILES, 0), via_mile)
    after = _samples(path, via_mile, min(via_mile + MAX_SPUR_MILES, path.miles[-1]))
    returns: dict[tuple[int, int], list[tuple[float, Point]]] = {}
    for mile, point in after:
        returns.setdefault(_spur_cell(point), []).append((mile, point))

    # Match the earliest departure with the latest return: the longest spur.
    for start, start_point in before:
        row, column = _spur_cell(start_point)
        end = max(
            (
                mile
                for dr in (-1, 0, 1)
                for dc in (-1, 0, 1)
                for mile, point in returns.get((row + dr, column + dc), ())
                if haversine_miles(start_point, point) <= SAME_ROAD_MILES
            ),
            default=None,
        )
        if end is not None:
            return _cut(path, start, end) if end - start > 4 * SAME_ROAD_MILES else path
    return path


def _spur_cell(point: Point) -> tuple[int, int]:
    return round(point.lat * SPUR_CELLS_PER_DEGREE), round(point.lon * SPUR_CELLS_PER_DEGREE)


def overlap(path: Path, other: Path) -> float:
    """Share of `path` that runs along the same roads as `other`, from 0 to 1."""
    nearby = {
        (row + dr, column + dc)
        for _, p in _samples(other, 0, other.miles[-1], OVERLAP_SAMPLE_MILES / 2)
        for row, column in [_overlap_cell(p)]
        for dr in (-1, 0, 1)
        for dc in (-1, 0, 1)
    }
    samples = _samples(path, 0, path.miles[-1], OVERLAP_SAMPLE_MILES)
    return sum(_overlap_cell(p) in nearby for _, p in samples) / len(samples)


def _overlap_cell(point: Point) -> tuple[int, int]:
    return round(point.lat * OVERLAP_CELLS_PER_DEGREE), round(point.lon * OVERLAP_CELLS_PER_DEGREE)


def _samples(
    path: Path, start: float, end: float, spacing: float = SPUR_SAMPLE_MILES
) -> list[tuple[float, Point]]:
    count = int((end - start) / spacing)
    miles = [start + i * spacing for i in range(count + 1)]
    return [(mile, _interpolate(path, mile)[0]) for mile in miles]


def _interpolate(path: Path, mile: float) -> tuple[Point, float]:
    i = min(max(bisect_right(path.miles, mile) - 1, 0), len(path.miles) - 2)
    gap = path.miles[i + 1] - path.miles[i]
    share = min((mile - path.miles[i]) / gap, 1.0) if gap > 0 else 0.0
    a, b = path.points[i], path.points[i + 1]
    point = Point(a.lat + (b.lat - a.lat) * share, a.lon + (b.lon - a.lon) * share)
    return point, path.seconds[i] + (path.seconds[i + 1] - path.seconds[i]) * share


def _cut(path: Path, start: float, end: float) -> Path:
    start_point, start_s = _interpolate(path, start)
    _, end_s = _interpolate(path, end)
    kept = [
        (p, m, s)
        for p, m, s in zip(path.points, path.miles, path.seconds, strict=True)
        if m < start
    ]
    kept.append((start_point, start, start_s))
    kept.extend(
        (p, m - (end - start), s - (end_s - start_s))
        for p, m, s in zip(path.points, path.miles, path.seconds, strict=True)
        if m > end
    )
    points, miles, seconds = zip(*kept, strict=True)
    return Path(points, miles, seconds)
