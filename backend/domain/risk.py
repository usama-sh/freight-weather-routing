"""Weather and load risk rules from the assessment brief.

The brief leaves some boundaries open. We resolve them as follows:
- Wind bands are continuous, so 34.5 mph is still Moderate and 35 mph is High.
- A rain or snow value shared by two bands (such as 0.25) takes the riskier band.
- "No Travel" for rain and snow is strictly greater than the limit, as written.
"""

from dataclasses import dataclass
from enum import IntEnum


class RiskLevel(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


@dataclass(frozen=True, slots=True)
class WeatherReading:
    wind_mph: float
    rain_in_per_hr: float
    snow_in_per_hr: float
    gust_mph: float | None = None  # Shown to the driver, never scored.


@dataclass(frozen=True, slots=True)
class RiskAssessment:
    wind: RiskLevel  # After load rules.
    rain: RiskLevel
    snow: RiskLevel
    raised_by_load: bool

    @property
    def level(self) -> RiskLevel:
        return max(self.wind, self.rain, self.snow)


HEAVY_LOAD_LB = 30_000
VERY_HEAVY_LOAD_LB = 40_000


def wind_risk(mph: float) -> RiskLevel:
    if mph >= 55:
        return RiskLevel.NO_TRAVEL
    if mph >= 45:
        return RiskLevel.SEVERE
    if mph >= 35:
        return RiskLevel.HIGH
    if mph >= 25:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def rain_risk(in_per_hr: float) -> RiskLevel:
    return _precipitation_risk(in_per_hr, moderate=0.10, high=0.25, severe=0.50, limit=1.00)


def snow_risk(in_per_hr: float) -> RiskLevel:
    return _precipitation_risk(in_per_hr, moderate=0.5, high=1.0, severe=2.0, limit=3.0)


def apply_load_rules(wind: RiskLevel, load_lb: float) -> RiskLevel:
    """Raise wind risk for heavy loads. Wind of 55 mph or more is already No Travel."""
    if wind is RiskLevel.SEVERE and load_lb > HEAVY_LOAD_LB:
        return RiskLevel.NO_TRAVEL
    if wind is RiskLevel.HIGH and load_lb > VERY_HEAVY_LOAD_LB:
        return RiskLevel.SEVERE
    return wind


def assess(weather: WeatherReading, load_lb: float) -> RiskAssessment:
    base_wind = wind_risk(weather.wind_mph)
    wind = apply_load_rules(base_wind, load_lb)
    return RiskAssessment(
        wind=wind,
        rain=rain_risk(weather.rain_in_per_hr),
        snow=snow_risk(weather.snow_in_per_hr),
        raised_by_load=wind > base_wind,
    )


def _precipitation_risk(
    value: float, *, moderate: float, high: float, severe: float, limit: float
) -> RiskLevel:
    if value > limit:
        return RiskLevel.NO_TRAVEL
    if value >= severe:
        return RiskLevel.SEVERE
    if value >= high:
        return RiskLevel.HIGH
    if value >= moderate:
        return RiskLevel.MODERATE
    return RiskLevel.LOW
