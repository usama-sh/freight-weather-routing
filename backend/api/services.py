"""Connects the adapters, the caches and the pure domain logic."""

import math
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from django.core.cache import cache, caches

from domain.corridor import Corridor, build_corridor
from domain.forecast import Cell, ForecastSnapshot, HourlyForecast, cell_for
from domain.planning import Plan, Trip, plan_trip
from domain.routes import Point, sample_checkpoints
from providers.open_meteo import OpenMeteo
from providers.photon import Photon, Place
from providers.routers import OsrmRouter, ValhallaRouter
from providers.routing import WANTED_ROUTES, RouteSearch, find_routes
from providers.sample_storm import SampleStorm

HEATMAP_HOURS = 48
# Together these stay within the weather service's 600 locations a minute.
MAX_CHECKPOINT_CELLS = 450
MAX_HEATMAP_CELLS = 150
CORRIDOR_SAMPLE_MILES = 10
FORECAST_DAYS = 16  # Counting today, in UTC.

ROUTES_TTL_S = 24 * 3600
INCOMPLETE_ROUTES_TTL_S = 10 * 60  # A router may have been down, so look again soon.
WEATHER_TTL_S = 3600
PLAN_TTL_S = 2 * 3600
GEOCODE_TTL_S = 24 * 3600

ROUTERS = (ValhallaRouter(), OsrmRouter())
WEATHER = OpenMeteo()
PLACES = Photon()


class BeyondForecast(Exception):
    """The trip ends after the last forecast hour."""


class PlanExpired(Exception):
    """The plan's snapshot is no longer stored, so the trip must be planned again."""


@dataclass(frozen=True, slots=True)
class ForecastWindow:
    start: datetime
    hours: int


@dataclass(frozen=True, slots=True)
class PlannedTrip:
    plan: Plan
    search: RouteSearch
    snapshot: ForecastSnapshot
    storm: SampleStorm | None  # None means live weather.


@dataclass(frozen=True, slots=True)
class SavedPlan:
    """Only what the heatmap needs later. Full routes can hold 100,000 points."""

    trip: Trip
    snapshot: ForecastSnapshot
    window: ForecastWindow
    storm: SampleStorm | None
    corridor_points: tuple[Point, ...]


@dataclass(frozen=True, slots=True)
class Heatmap:
    corridor: Corridor
    snapshot: ForecastSnapshot
    trip: Trip


def search_places(query: str) -> list[Place]:
    key = f"geocode:{uuid.uuid5(uuid.NAMESPACE_URL, query.casefold())}"
    places: list[Place] | None = cache.get(key)
    if places is None:
        places = PLACES.search(query)
        cache.set(key, places, GEOCODE_TTL_S)
    return places


def plan(
    origin: Point, destination: Point, trip: Trip, *, sample_storm: bool = False
) -> PlannedTrip:
    search = _routes(origin, destination)
    routes = [option.route for option in search.options]

    last_arrival = trip.departure + timedelta(seconds=max(r.duration_s for r in routes))
    last_hour = _last_forecast_hour(datetime.now(UTC))
    if last_arrival >= last_hour:
        raise BeyondForecast

    window = _window(trip.departure, last_arrival, last_hour)
    step, cells = _checkpoint_cells(
        checkpoint.point
        for route in routes
        for checkpoint in sample_checkpoints(route, trip.departure, trip.spacing_miles)
    )
    storm = (
        SampleStorm.on_route(routes[0], trip.departure, trip.spacing_miles)
        if sample_storm
        else None
    )
    forecasts = _forecasts(cells, window, storm)
    snapshot = ForecastSnapshot(uuid.uuid4().hex, forecasts, step)
    corridor_points = tuple(
        checkpoint.point
        for route in routes
        for checkpoint in sample_checkpoints(route, trip.departure, CORRIDOR_SAMPLE_MILES)
    )
    saved = SavedPlan(trip, snapshot, window, storm, corridor_points)
    caches["plans"].set(snapshot.id, saved, PLAN_TTL_S)
    return PlannedTrip(plan_trip(trip, routes, snapshot), search, snapshot, storm)


def heatmap(snapshot_id: str) -> Heatmap:
    """Extend the plan's own snapshot, so the map never contradicts the checkpoints."""
    saved: SavedPlan | None = caches["plans"].get(snapshot_id)
    if saved is None:
        raise PlanExpired

    snapshot = saved.snapshot
    corridor = build_corridor(saved.corridor_points, MAX_HEATMAP_CELLS)
    missing = set(corridor.cells) - snapshot.cells.keys()
    cells = {**_forecasts(missing, saved.window, saved.storm), **snapshot.cells}
    return Heatmap(corridor, ForecastSnapshot(snapshot.id, cells), saved.trip)


def _checkpoint_cells(points: Iterable[Point]) -> tuple[int, set[Cell]]:
    """The finest weather grid that covers every checkpoint within the quota."""
    places = list(points)
    step = 1
    while len(cells := {cell_for(point, step) for point in places}) > MAX_CHECKPOINT_CELLS:
        step += 1
    return step, cells


def _routes(origin: Point, destination: Point) -> RouteSearch:
    ends = f"{origin.lat:.4f},{origin.lon:.4f}:{destination.lat:.4f},{destination.lon:.4f}"
    store = caches["routes"]
    search: RouteSearch | None = store.get(ends)
    if search is None:
        search = find_routes(origin, destination, ROUTERS)
        complete = search.truck_aware and len(search.options) == WANTED_ROUTES
        store.set(ends, search, ROUTES_TTL_S if complete else INCOMPLETE_ROUTES_TTL_S)
    return search


def _last_forecast_hour(now: datetime) -> datetime:
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight + timedelta(days=FORECAST_DAYS, hours=-1)


def _window(departure: datetime, last_arrival: datetime, last_hour: datetime) -> ForecastWindow:
    """Whole hours covering the trip and the slider, in 24-hour steps to reuse the cache.

    It stops at the last forecast hour, because Open-Meteo refuses a request that goes past it.
    """
    start = departure.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    end = max(last_arrival, departure + timedelta(hours=HEATMAP_HOURS))
    hours_needed = math.ceil((end - start) / timedelta(hours=1)) + 2
    hours_available = (last_hour - start) // timedelta(hours=1) + 1
    return ForecastWindow(start, min(math.ceil(hours_needed / 24) * 24, hours_available))


def _forecasts(
    cells: Iterable[Cell], window: ForecastWindow, storm: SampleStorm | None
) -> dict[Cell, HourlyForecast]:
    if storm:  # Never cached, so invented weather cannot leak into live plans.
        return storm.fetch(cells, window.start, window.hours)

    store = caches["weather"]
    prefix = f"{window.start:%Y%m%d%H}:{window.hours}"
    keys = {f"{prefix}:{lat}:{lon}": (lat, lon) for lat, lon in cells}
    found = {keys[key]: forecast for key, forecast in store.get_many(keys).items()}

    fetched = WEATHER.fetch(
        sorted(cell for cell in keys.values() if cell not in found), window.start, window.hours
    )
    store.set_many({f"{prefix}:{c[0]}:{c[1]}": f for c, f in fetched.items()}, WEATHER_TTL_S)
    return found | fetched
