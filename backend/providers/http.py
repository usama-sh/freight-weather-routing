"""Shared HTTP client and the errors adapters may raise."""

import time
from threading import Lock
from typing import Any

import httpx

USER_AGENT = "weather-truck-routing/0.1"


class ProviderUnavailable(Exception):
    """The service failed or timed out. Another provider or a later try may work."""


class RateLimited(ProviderUnavailable):
    """We sent too many requests. Trying again at once would only make it worse."""


class RequestRefused(Exception):
    """The service answered, but cannot handle this request (for example, no road)."""


class Pacer:
    """Spaces out requests to a shared public server, across all threads."""

    def __init__(self, seconds_between_requests: float) -> None:
        self._gap = seconds_between_requests
        self._lock = Lock()
        self._next_at = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            send_at = max(now, self._next_at)
            self._next_at = send_at + self._gap
        time.sleep(send_at - now)


def new_client(timeout_s: float) -> httpx.Client:
    return httpx.Client(timeout=timeout_s, headers={"User-Agent": USER_AGENT})


def get_json(client: httpx.Client, url: str, params: dict[str, Any]) -> Any:
    try:
        response = client.get(url, params=params)
    except httpx.HTTPError as error:
        raise ProviderUnavailable(f"{type(error).__name__} from {httpx.URL(url).host}") from error
    if response.status_code == 429:
        raise RateLimited(f"HTTP 429 from {response.url.host}")
    if response.status_code >= 500:
        raise ProviderUnavailable(f"HTTP {response.status_code} from {response.url.host}")
    if response.is_error:
        reason = response.text[:200]
        raise RequestRefused(f"HTTP {response.status_code} from {response.url.host}: {reason}")
    try:
        return response.json()
    except ValueError as error:
        raise ProviderUnavailable(f"Invalid JSON from {response.url.host}") from error
