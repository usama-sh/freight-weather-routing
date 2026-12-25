import pytest

from domain.routes import Point
from providers.geometry import Path, decode_polyline, join, miles_along, overlap, trim_spur


def path_through(*coordinates):
    points = tuple(Point(lat, lon) for lat, lon in coordinates)
    miles = miles_along(points)
    return Path(points, miles, tuple(m * 60 for m in miles))  # One mile per minute.


def test_decodes_the_reference_polyline():
    points = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@", precision=5)
    assert points == (Point(38.5, -120.2), Point(40.7, -120.95), Point(43.252, -126.453))


def test_join_continues_miles_and_time():
    first, second = path_through((40, -100), (40, -99)), path_through((40, -99), (40, -98))
    joined = join(first, second)
    assert len(joined.points) == 3
    assert joined.miles[-1] == pytest.approx(first.miles[-1] * 2)
    assert joined.seconds[-1] == pytest.approx(first.seconds[-1] * 2)


def test_spur_is_removed_from_distance_and_time():
    # East along a road, 0.1 degrees north to the detour point, back, then east again.
    out = path_through((40, -100), (40, -99.5), (40.1, -99.5))
    back = path_through((40.1, -99.5), (40, -99.5), (40, -99))
    clean = path_through((40, -100), (40, -99.5), (40, -99))
    trimmed = trim_spur(join(out, back), out.miles[-1])
    assert trimmed.miles[-1] == pytest.approx(clean.miles[-1], abs=0.2)
    assert trimmed.seconds[-1] == pytest.approx(clean.seconds[-1], abs=12)
    assert max(p.lat for p in trimmed.points) < 40.01
    assert list(trimmed.miles) == sorted(trimmed.miles)


def test_a_long_spur_is_removed_completely():
    out = path_through((40, -100), (40, -99.5), (40.65, -99.5))  # 45 miles each way.
    back = path_through((40.65, -99.5), (40, -99.5), (40, -99))
    trimmed = trim_spur(join(out, back), out.miles[-1])
    assert max(p.lat for p in trimmed.points) < 40.01


def test_route_without_a_spur_is_unchanged():
    path = path_through((40, -100), (40.1, -99.5), (40, -99))
    assert trim_spur(path, path.miles[1]) == path


def test_overlap():
    main = path_through((40, -100), (40, -99), (40, -98))
    assert overlap(main, main) == 1
    assert overlap(main, path_through((41, -100), (41, -98))) == 0
    half = path_through((40, -100), (40, -99), (41, -98))
    assert overlap(main, half) == pytest.approx(0.5, abs=0.05)
