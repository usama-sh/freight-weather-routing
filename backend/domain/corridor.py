"""The strip of weather cells around a trip's routes, used by the heatmap."""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from domain.forecast import CELLS_PER_DEGREE, Cell
from domain.routes import Point

MILES_PER_DEGREE_LAT = 69.0
MIN_HALF_WIDTH_MILES = 25.0
STEPS_IN_CELLS = (1, 2, 3, 4, 5, 8, 10, 15, 20)  # 0.1 to 2 degrees between heatmap cells.


@dataclass(frozen=True, slots=True)
class Corridor:
    step_degrees: float
    cells: tuple[Cell, ...]


def build_corridor(points: Sequence[Point], max_cells: int) -> Corridor:
    """Use the finest regular grid that covers every point within `max_cells` cells."""
    for step in STEPS_IN_CELLS:
        cells = _cells_near(points, step)
        if len(cells) <= max_cells:
            break
    return Corridor(step / CELLS_PER_DEGREE, tuple(sorted(cells)))


def _cells_near(points: Iterable[Point], step: int) -> set[Cell]:
    step_degrees = step / CELLS_PER_DEGREE
    min_reach = MIN_HALF_WIDTH_MILES / MILES_PER_DEGREE_LAT
    # At least half a step each way, so every point has its nearest cell on a coarse grid.
    lat_reach = max(min_reach, step_degrees / 2)
    cells: set[Cell] = set()
    for point in points:
        lon_reach = max(min_reach / max(math.cos(math.radians(point.lat)), 0.1), step_degrees / 2)
        for row in _grid_range(point.lat, lat_reach, step_degrees):
            for column in _grid_range(point.lon, lon_reach, step_degrees):
                cells.add((row * step, column * step))
    return cells


def _grid_range(center: float, reach: float, step: float) -> range:
    return range(math.ceil((center - reach) / step), math.floor((center + reach) / step) + 1)
