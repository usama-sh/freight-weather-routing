import pytest

from domain.risk import RiskLevel, WeatherReading, assess, rain_risk, snow_risk, wind_risk

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = RiskLevel


@pytest.mark.parametrize(
    ("mph", "expected"),
    [
        (0, LOW),
        (24.9, LOW),
        (25, MODERATE),
        (34, MODERATE),
        (34.9, MODERATE),
        (35, HIGH),
        (44.9, HIGH),
        (45, SEVERE),
        (54.9, SEVERE),
        (55, NO_TRAVEL),
        (90, NO_TRAVEL),
    ],
)
def test_wind_thresholds(mph, expected):
    assert wind_risk(mph) is expected


@pytest.mark.parametrize(
    ("inches", "expected"),
    [
        (0, LOW),
        (0.099, LOW),
        (0.10, MODERATE),
        (0.249, MODERATE),
        (0.25, HIGH),
        (0.499, HIGH),
        (0.50, SEVERE),
        (1.00, SEVERE),
        (1.001, NO_TRAVEL),
    ],
)
def test_rain_thresholds(inches, expected):
    assert rain_risk(inches) is expected


@pytest.mark.parametrize(
    ("inches", "expected"),
    [
        (0, LOW),
        (0.49, LOW),
        (0.5, MODERATE),
        (0.99, MODERATE),
        (1.0, HIGH),
        (1.99, HIGH),
        (2.0, SEVERE),
        (3.0, SEVERE),
        (3.01, NO_TRAVEL),
    ],
)
def test_snow_thresholds(inches, expected):
    assert snow_risk(inches) is expected


@pytest.mark.parametrize(
    ("mph", "load_lb", "expected", "raised"),
    [
        (55, 0, NO_TRAVEL, False),
        (45, 30_000, SEVERE, False),
        (45, 30_001, NO_TRAVEL, True),
        (54.9, 30_001, NO_TRAVEL, True),
        (35, 40_000, HIGH, False),
        (35, 40_001, SEVERE, True),
        # A load rule applies once: 44.9 mph becomes Severe, not No Travel.
        (44.9, 80_000, SEVERE, True),
        (34.9, 80_000, MODERATE, False),
    ],
)
def test_load_rules(mph, load_lb, expected, raised):
    result = assess(WeatherReading(mph, 0, 0), load_lb)
    assert result.level is expected
    assert result.raised_by_load is raised


def test_worst_condition_sets_the_level():
    assert assess(WeatherReading(30, 0.6, 1.5), 0).level is SEVERE
    assert assess(WeatherReading(0, 0, 3.5), 0).level is NO_TRAVEL


def test_load_does_not_raise_rain_or_snow():
    assert assess(WeatherReading(0, 0.6, 0), 80_000).level is SEVERE


def test_gusts_are_not_scored():
    assert assess(WeatherReading(10, 0, 0, gust_mph=70), 80_000).level is LOW
