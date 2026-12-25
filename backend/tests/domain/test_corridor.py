from domain.corridor import build_corridor
from domain.forecast import cell_center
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


def test_every_route_point_is_surrounded():
    corridor = build_corridor(LONG, 200)
    centers = [cell_center(cell) for cell in corridor.cells]
    reach = corridor.step_degrees
    for point in LONG:
        near = [
            c
            for c in centers
            if abs(c.lat - point.lat) <= reach and abs(c.lon - point.lon) <= reach
        ]
        assert len(near) >= 4
