"""Score each route against one forecast snapshot, then rank and recommend."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from domain.forecast import ForecastSnapshot
from domain.risk import RiskAssessment, RiskLevel, WeatherReading, assess
from domain.routes import Checkpoint, Route, sample_checkpoints

ALLOWED_SPACING_MILES = (10, 25, 50)
# Average risks this close count as equal: one level higher on 5 of every 100 miles.
AVERAGE_RISK_TIE = 0.05


@dataclass(frozen=True, slots=True)
class Trip:
    departure: datetime
    load_lb: float
    spacing_miles: int

    def __post_init__(self) -> None:
        if self.departure.tzinfo is None:
            raise ValueError("Departure must include a time zone")
        if self.load_lb < 0:
            raise ValueError("Load weight cannot be negative")
        if self.spacing_miles not in ALLOWED_SPACING_MILES:
            raise ValueError(f"Checkpoint spacing must be one of {ALLOWED_SPACING_MILES}")


@dataclass(frozen=True, slots=True)
class ScoredCheckpoint:
    """Weather and risk are both None when the forecast is missing. That is never Low."""

    checkpoint: Checkpoint
    weather: WeatherReading | None
    risk: RiskAssessment | None


@dataclass(frozen=True, slots=True)
class ScoredRoute:
    route: Route
    checkpoints: tuple[ScoredCheckpoint, ...]

    def miles_at(self, level: RiskLevel) -> float:
        return sum(
            c.checkpoint.miles_covered for c in self.checkpoints if c.risk and c.risk.level is level
        )

    @property
    def unknown_miles(self) -> float:
        return sum(c.checkpoint.miles_covered for c in self.checkpoints if c.risk is None)

    @property
    def average_risk(self) -> float | None:
        """Mile-weighted mean from 0 (Low) to 4 (No Travel), over miles with a forecast."""
        known = [(c.risk.level, c.checkpoint.miles_covered) for c in self.checkpoints if c.risk]
        if not known:
            return None
        return sum(level * miles for level, miles in known) / sum(miles for _, miles in known)

    @property
    def is_fully_forecast(self) -> bool:
        return all(c.risk for c in self.checkpoints)

    @property
    def is_travelable(self) -> bool:
        return not any(c.risk and c.risk.level is RiskLevel.NO_TRAVEL for c in self.checkpoints)


class Verdict(StrEnum):
    RECOMMENDED = "recommended"
    DO_NOT_DEPART = "do_not_depart"
    NOT_ENOUGH_DATA = "not_enough_data"


@dataclass(frozen=True, slots=True)
class Plan:
    trip: Trip
    snapshot_id: str
    ranked: tuple[ScoredRoute, ...]  # Best first.
    verdict: Verdict

    @property
    def recommended(self) -> ScoredRoute | None:
        return self.ranked[0] if self.verdict is Verdict.RECOMMENDED else None


def plan_trip(trip: Trip, routes: Sequence[Route], snapshot: ForecastSnapshot) -> Plan:
    """Pure function: the same trip, routes and snapshot always give the same plan."""
    if not routes:
        raise ValueError("At least one route is required")
    ranked = _rank(score_route(trip, r, snapshot) for r in routes)
    return Plan(trip, snapshot.id, ranked, _verdict(ranked))


def score_route(trip: Trip, route: Route, snapshot: ForecastSnapshot) -> ScoredRoute:
    scored = []
    for checkpoint in sample_checkpoints(route, trip.departure, trip.spacing_miles):
        weather = snapshot.reading_at(checkpoint.point, checkpoint.eta)
        risk = assess(weather, trip.load_lb) if weather else None
        scored.append(ScoredCheckpoint(checkpoint, weather, risk))
    return ScoredRoute(route, tuple(scored))


def _rank(routes: Iterable[ScoredRoute]) -> tuple[ScoredRoute, ...]:
    """The brief's order, except that nearly equal average risks count as a tie.

    Each place goes to the fastest route whose average risk is close to the lowest one left.
    Otherwise a long detour could win just because its extra calm miles dilute the average.
    """
    remaining = sorted(routes, key=lambda r: (_severity_key(r), _average(r), r.route.duration_s))
    ranked = []
    while remaining:
        safest = remaining[0]
        tied = [
            r
            for r in remaining
            if _severity_key(r) == _severity_key(safest)
            and round(_average(r) - _average(safest), 3) <= AVERAGE_RISK_TIE
        ]
        best = min(tied, key=lambda r: r.route.duration_s)
        ranked.append(best)
        remaining.remove(best)
    return tuple(ranked)


def _severity_key(scored: ScoredRoute) -> tuple[bool, bool, float, float, float]:
    """Everything that outranks average risk, with routes we can recommend first.

    Miles are rounded so floating-point noise cannot decide a tie.
    """
    return (
        not scored.is_travelable,
        not scored.is_fully_forecast,
        round(scored.miles_at(RiskLevel.NO_TRAVEL), 1),
        round(scored.miles_at(RiskLevel.SEVERE), 1),
        round(scored.miles_at(RiskLevel.HIGH), 1),
    )


def _average(scored: ScoredRoute) -> float:
    """Average risk as the API reports it. With no forecast at all, assume the worst."""
    average = scored.average_risk
    return round(average, 3) if average is not None else float(RiskLevel.NO_TRAVEL)


def _verdict(ranked: tuple[ScoredRoute, ...]) -> Verdict:
    if ranked[0].is_fully_forecast and ranked[0].is_travelable:
        return Verdict.RECOMMENDED
    if not any(scored.is_travelable for scored in ranked):
        return Verdict.DO_NOT_DEPART
    return Verdict.NOT_ENOUGH_DATA
