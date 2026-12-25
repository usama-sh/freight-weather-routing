"""Hourly forecasts, and the snapshot that every part of one plan reads from."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from domain.risk import WeatherReading
from domain.routes import Point

CELLS_PER_DEGREE = 10  # 0.1 degree cells, about 7 miles north to south.
HOUR = timedelta(hours=1)

type Cell = tuple[int, int]
type HourlyValues = tuple[float | None, ...]


def cell_for(point: Point, step: int = 1) -> Cell:
    """Snap a point to every `step`-th weather cell, so nearby checkpoints share a forecast."""
    scale = CELLS_PER_DEGREE / step
    return round(point.lat * scale) * step, round(point.lon * scale) * step


def cell_center(cell: Cell) -> Point:
    return Point(cell[0] / CELLS_PER_DEGREE, cell[1] / CELLS_PER_DEGREE)


@dataclass(frozen=True, slots=True)
class HourlyForecast:
    """Hourly values for one place, using Open-Meteo's timing.

    Wind is the speed at the stated hour. Rain and snow describe the hour that
    ends at the stated hour, so the 15:00 rain value fell between 14:00 and 15:00.
    """

    start: datetime
    wind_mph: HourlyValues
    rain_in: HourlyValues
    snow_in: HourlyValues

    def __post_init__(self) -> None:
        if self.start.tzinfo is None:
            raise ValueError("Forecast start must include a time zone")
        if len({len(self.wind_mph), len(self.rain_in), len(self.snow_in)}) != 1:
            raise ValueError("Every forecast variable needs the same number of hours")

    def reading_at(self, moment: datetime) -> WeatherReading | None:
        """Weather for the hour containing `moment`, or None if any scored value is missing."""
        hours_in, past_the_hour = divmod(moment - self.start, HOUR)
        if hours_in < 0 or hours_in + 1 >= len(self.wind_mph):
            return None

        hour_end = hours_in + 1
        rain, snow = self.rain_in[hour_end], self.snow_in[hour_end]
        wind_before, wind_after = self.wind_mph[hours_in], self.wind_mph[hour_end]
        # Exactly on the hour we know the wind. Between hours, take the worse neighbour.
        if not past_the_hour:
            wind_after = wind_before
        if rain is None or snow is None or wind_before is None or wind_after is None:
            return None

        return WeatherReading(
            wind_mph=max(wind_before, wind_after),
            rain_in_per_hr=rain,
            snow_in_per_hr=snow,
        )


@dataclass(frozen=True, slots=True)
class ForecastSnapshot:
    """One fetch of the weather. The ranking and the heatmap must share the same one."""

    id: str
    cells: Mapping[Cell, HourlyForecast]
    step: int = 1  # Longer trips use a coarser grid.

    def reading_at(self, point: Point, moment: datetime) -> WeatherReading | None:
        forecast = self.cells.get(cell_for(point, self.step))
        return forecast.reading_at(moment.astimezone(UTC)) if forecast else None
