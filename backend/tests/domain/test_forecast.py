from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone

import pytest

from domain.forecast import ForecastSnapshot, HourlyForecast, cell_center, cell_for
from domain.routes import Point

START = datetime(2026, 12, 26, 14, tzinfo=UTC)
FORECAST = HourlyForecast(
    start=START,
    wind_mph=(10, 30, 20),
    rain_in=(9, 0.2, 0.7),
    snow_in=(9, 0.0, 1.5),
)


def test_between_hours_uses_the_hour_we_are_in():
    reading = FORECAST.reading_at(START + timedelta(minutes=20))
    assert reading.rain_in_per_hr == 0.2  # The 15:00 value covers 14:00 to 15:00.
    assert reading.snow_in_per_hr == 0.0


@pytest.mark.parametrize(("minutes", "wind"), [(0, 10), (1, 30), (60, 30), (90, 30)])
def test_wind_is_exact_on_the_hour_and_worst_neighbour_between(minutes, wind):
    assert FORECAST.reading_at(START + timedelta(minutes=minutes)).wind_mph == wind


@pytest.mark.parametrize("minutes", [-1, 120, 600])
def test_outside_the_forecast_is_missing(minutes):
    assert FORECAST.reading_at(START + timedelta(minutes=minutes)) is None


@pytest.mark.parametrize("field", ["wind_mph", "rain_in", "snow_in"])
def test_a_missing_scored_value_makes_the_reading_missing(field):
    forecast = replace(FORECAST, **{field: (0, None, 0)})
    assert forecast.reading_at(START + timedelta(minutes=30)) is None


def test_snapshot_converts_time_zones_and_shares_cells():
    snapshot = ForecastSnapshot("s", {cell_for(Point(41.88, -87.63)): FORECAST})
    chicago_time = START.astimezone(timezone(timedelta(hours=-6)))
    assert snapshot.reading_at(Point(41.92, -87.58), chicago_time) == FORECAST.reading_at(START)
    assert snapshot.reading_at(Point(35, -90), START) is None


def test_cell_center_maps_back_to_its_cell():
    cell = cell_for(Point(41.8781, -87.6298))
    assert cell == (419, -876)
    assert cell_for(cell_center(cell)) == cell


def test_forecast_rejects_naive_start_and_uneven_hours():
    with pytest.raises(ValueError):
        replace(FORECAST, start=datetime(2026, 12, 26))
    with pytest.raises(ValueError):
        replace(FORECAST, rain_in=(0,))


def test_a_coarser_snapshot_shares_one_forecast_between_nearby_points():
    snapshot = ForecastSnapshot("s", {cell_for(Point(41.88, -87.63), 3): FORECAST}, step=3)
    assert snapshot.reading_at(Point(41.95, -87.55), START) == FORECAST.reading_at(START)
    assert snapshot.reading_at(Point(42.3, -87.63), START) is None
