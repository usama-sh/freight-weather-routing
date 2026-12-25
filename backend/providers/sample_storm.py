"""An invented storm for demos, so the risk rules can be seen on a calm day.

It has the same `fetch` as OpenMeteo. The API labels every plan that uses it.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from domain.forecast import Cell, HourlyForecast, cell_center
from domain.routes import Point, Route, haversine_miles, sample_checkpoints

CALM_WIND_MPH = 8.0
STORM_WIND_MPH = 44.0  # Added at the center, for a peak of 52 mph (Severe).
STORM_RAIN_IN_PER_HR = 0.45
GUST_FACTOR = 1.35
EASTWARD_MPH = 12.0
MILES_PER_DEGREE = 69.0


@dataclass(frozen=True, slots=True)
class SampleStorm:
    """A round storm drifting east, centered on `center` at time `peak`."""

    center: Point
    peak: datetime
    radius_miles: float

    @classmethod
    def on_route(cls, route: Route, departure: datetime) -> "SampleStorm":
        """Meet the truck halfway, small enough that other routes can go around."""
        halfway = sample_checkpoints(route, departure, route.distance_miles / 2)[1]
        radius = min(max(route.distance_miles * 0.08, 12.0), 90.0)
        return cls(halfway.point, halfway.eta, radius)

    def fetch(
        self, cells: Iterable[Cell], start: datetime, hours: int
    ) -> dict[Cell, HourlyForecast]:
        times = [start.astimezone(UTC) + timedelta(hours=h) for h in range(hours)]
        return {cell: self._forecast(cell_center(cell), times) for cell in cells}

    def _forecast(self, place: Point, times: list[datetime]) -> HourlyForecast:
        strength = [self._strength(place, time) for time in times]
        wind = tuple(CALM_WIND_MPH + STORM_WIND_MPH * s for s in strength)
        return HourlyForecast(
            start=times[0],
            wind_mph=wind,
            gust_mph=tuple(w * GUST_FACTOR for w in wind),
            rain_in=tuple(STORM_RAIN_IN_PER_HR * s for s in strength),
            snow_in=(0.0,) * len(times),
        )

    def _strength(self, place: Point, time: datetime) -> float:
        """1 at the center, fading to almost nothing at twice the radius."""
        hours_from_peak = (time - self.peak) / timedelta(hours=1)
        miles_per_degree_lon = MILES_PER_DEGREE * math.cos(math.radians(self.center.lat))
        drift = EASTWARD_MPH * hours_from_peak / miles_per_degree_lon
        distance = haversine_miles(place, Point(self.center.lat, self.center.lon + drift))
        return math.exp(-((distance / self.radius_miles) ** 2))
