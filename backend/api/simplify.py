"""Fewer points for drawing. Risk and ETAs always use the full route."""

import math
from collections.abc import Sequence

from domain.routes import Point

TOLERANCE_DEGREES = 0.0004  # About 40 metres.


def simplify(points: Sequence[Point], tolerance: float = TOLERANCE_DEGREES) -> list[Point]:
    """Douglas-Peucker with a stack, since long routes would overflow recursion."""
    keep = {0, len(points) - 1}
    pending = [(0, len(points) - 1)]
    while pending:
        start, end = pending.pop()
        farthest, distance = start, tolerance
        for i in range(start + 1, end):
            offset = _distance_to_segment(points[i], points[start], points[end])
            if offset > distance:
                farthest, distance = i, offset
        if farthest != start:
            keep.add(farthest)
            pending += [(start, farthest), (farthest, end)]
    return [points[i] for i in sorted(keep)]


def _distance_to_segment(p: Point, a: Point, b: Point) -> float:
    dx, dy = b.lon - a.lon, b.lat - a.lat
    length_squared = dx * dx + dy * dy
    share = 0.0
    if length_squared > 0:
        share = max(0.0, min(1.0, ((p.lon - a.lon) * dx + (p.lat - a.lat) * dy) / length_squared))
    return math.hypot(p.lon - a.lon - share * dx, p.lat - a.lat - share * dy)
