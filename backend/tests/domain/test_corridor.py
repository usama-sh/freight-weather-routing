from domain.corridor import build_corridor
from domain.forecast import cell_for
from domain.routes import Point

SHORT = [Point(32.8, -96.8), Point(32.7, -96.7)]
LONG = [Point(35 + i * 0.05, -118 + i * 0.44) for i in range(100)]


def test_short_trips_get_a_finer_grid_than_long_ones():
    assert build_corridor(SHORT, 200).step_degrees < build_corridor(LONG, 200).step_degrees


def test_grid_respects_the_limit_and_is_regular():
    corridor = build_corridor(LONG, 200)
    step = round(corridor.step_degrees * 10)
    assert 0 < len(corridor.cells) <= 200
    assert all(lat % step == 0 and lon % step == 0 for lat, lon in corridor.cells)


def test_every_route_point_has_its_nearest_cell():
    corridor = build_corridor(LONG, 60)
    step = round(corridor.step_degrees * 10)
    assert step >= 8  # Coarse enough that the minimum width no longer guarantees it.
    assert {cell_for(point, step) for point in LONG} <= set(corridor.cells)
