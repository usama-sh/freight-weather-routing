"""Domain objects to JSON-ready dictionaries."""

from datetime import timedelta
from typing import Any

from api.services import HEATMAP_HOURS, Heatmap, PlannedTrip
from api.simplify import simplify
from domain.forecast import cell_center
from domain.planning import ScoredCheckpoint, ScoredRoute
from domain.risk import RiskLevel, assess
from providers.photon import Place
from providers.routing import RouteOption


def place_json(place: Place) -> dict[str, Any]:
    return {"label": place.label, "lat": place.point.lat, "lon": place.point.lon}


def plan_json(planned: PlannedTrip) -> dict[str, Any]:
    plan, search = planned.plan, planned.search
    options = {option.route.id: option for option in search.options}
    return {
        "snapshot_id": planned.snapshot.id,
        "forecast_fetched_at": planned.snapshot.fetched_at,
        "weather_source": "sample_storm" if planned.storm else "live",
        "verdict": plan.verdict,
        "recommended_route_id": plan.recommended.route.id if plan.recommended else None,
        "routing": {"engine": search.engine, "truck_aware": search.truck_aware},
        "routes": [_route_json(scored, options[scored.route.id]) for scored in plan.ranked],
    }


def heatmap_json(heatmap: Heatmap) -> dict[str, Any]:
    """Per-cell rows of hourly values. The slider only changes which column is drawn."""
    moments = [heatmap.trip.departure + timedelta(hours=h) for h in range(HEATMAP_HOURS + 1)]
    cells = []
    for cell in heatmap.corridor.cells:
        center = cell_center(cell)
        readings = [heatmap.snapshot.reading_at(center, moment) for moment in moments]
        cells.append(
            {
                "lat": center.lat,
                "lon": center.lon,
                "risk": [
                    int(assess(r, heatmap.trip.load_lb).level) if r else None for r in readings
                ],
                "wind_mph": [round(r.wind_mph, 1) if r else None for r in readings],
                "rain_in_per_hr": [round(r.rain_in_per_hr, 3) if r else None for r in readings],
                "snow_in_per_hr": [round(r.snow_in_per_hr, 2) if r else None for r in readings],
            }
        )
    return {
        "snapshot_id": heatmap.snapshot.id,
        "start": heatmap.trip.departure,
        "hours": HEATMAP_HOURS,
        "step_degrees": heatmap.corridor.step_degrees,
        "cells": cells,
    }


def _route_json(scored: ScoredRoute, option: RouteOption) -> dict[str, Any]:
    average = scored.average_risk
    return {
        "id": scored.route.id,
        "highways": option.highways,
        "distance_miles": round(scored.route.distance_miles, 1),
        "duration_s": round(scored.route.duration_s),
        "average_risk": round(average, 3) if average is not None else None,
        "miles_by_risk": {
            level.name.lower(): round(scored.miles_at(level), 1) for level in RiskLevel
        },
        "unknown_miles": round(scored.unknown_miles, 1),
        "geometry": [[round(p.lon, 5), round(p.lat, 5)] for p in simplify(scored.route.points)],
        "checkpoints": [_checkpoint_json(c) for c in scored.checkpoints],
    }


def _checkpoint_json(scored: ScoredCheckpoint) -> dict[str, Any]:
    checkpoint, weather, risk = scored.checkpoint, scored.weather, scored.risk
    return {
        "lat": round(checkpoint.point.lat, 5),
        "lon": round(checkpoint.point.lon, 5),
        "mile": round(checkpoint.mile, 1),
        "eta": checkpoint.eta,
        "miles_covered": round(checkpoint.miles_covered, 1),
        "risk": risk.level.name.lower() if risk else None,
        "raised_by_load": risk.raised_by_load if risk else False,
        "weather": {
            "wind_mph": round(weather.wind_mph, 1),
            "gust_mph": round(weather.gust_mph, 1) if weather.gust_mph is not None else None,
            "rain_in_per_hr": round(weather.rain_in_per_hr, 3),
            "snow_in_per_hr": round(weather.snow_in_per_hr, 2),
        }
        if weather
        else None,
    }
