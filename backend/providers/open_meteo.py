"""Hourly forecasts from Open-Meteo."""

import logging
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import batched
from typing import Any

from domain.forecast import Cell, HourlyForecast, HourlyValues, cell_center
from providers.http import ProviderUnavailable, RateLimited, RequestRefused, get_json, new_client

logger = logging.getLogger(__name__)

BATCH_SIZE = 50  # Larger batches were several times slower in testing.
PARALLEL_BATCHES = 6
VARIABLES = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall"


class OpenMeteo:
    def __init__(self, api_key: str = "") -> None:
        self._client = new_client(timeout_s=15)
        self._api_key = api_key
        host = "customer-api.open-meteo.com" if api_key else "api.open-meteo.com"
        self._url = f"https://{host}/v1/forecast"

    def fetch(
        self, cells: Iterable[Cell], start: datetime, hours: int
    ) -> dict[Cell, HourlyForecast]:
        """Forecasts by cell. Cells whose batch fails are left out, and so become Unknown."""
        batches = list(batched(cells, BATCH_SIZE))
        if not batches:
            return {}

        def load(batch: Sequence[Cell]) -> dict[Cell, HourlyForecast]:
            for attempt in (1, 2):
                try:
                    return self._fetch_batch(batch, start, hours)
                except RateLimited as error:
                    logger.warning("Weather batch skipped: %s", error)
                    break
                except (ProviderUnavailable, RequestRefused) as error:
                    logger.warning("Weather batch failed (attempt %d): %s", attempt, error)
            return {}

        with ThreadPoolExecutor(PARALLEL_BATCHES) as pool:
            return {cell: f for found in pool.map(load, batches) for cell, f in found.items()}

    def _fetch_batch(
        self, cells: Sequence[Cell], start: datetime, hours: int
    ) -> dict[Cell, HourlyForecast]:
        centers = [cell_center(cell) for cell in cells]
        params = {
            "latitude": ",".join(f"{p.lat:.1f}" for p in centers),
            "longitude": ",".join(f"{p.lon:.1f}" for p in centers),
            "hourly": VARIABLES,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "start_hour": _hour(start),
            "end_hour": _hour(start + timedelta(hours=hours - 1)),
        }
        if self._api_key:
            params["apikey"] = self._api_key
        data = get_json(self._client, self._url, params)
        places = data if isinstance(data, list) else [data]  # One location is not in a list.
        try:
            return {
                cell: _parse(place["hourly"]) for cell, place in zip(cells, places, strict=True)
            }
        except (LookupError, TypeError, ValueError) as error:
            raise ProviderUnavailable("Unexpected response from Open-Meteo") from error


def _hour(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:00")


def _parse(hourly: dict[str, Any]) -> HourlyForecast:
    return HourlyForecast(
        start=datetime.fromisoformat(hourly["time"][0]).replace(tzinfo=UTC),
        wind_mph=tuple(hourly["wind_speed_10m"]),
        gust_mph=tuple(hourly["wind_gusts_10m"]),
        rain_in=_sum(hourly["rain"], hourly["showers"]),  # Showers are rain too.
        snow_in=tuple(hourly["snowfall"]),
    )


def _sum(first: list[float | None], second: list[float | None]) -> HourlyValues:
    return tuple(
        None if a is None or b is None else a + b for a, b in zip(first, second, strict=True)
    )
