"""Shared HTTP client and the errors adapters may raise."""

from typing import Any

import httpx

USER_AGENT = "weather-truck-routing/0.1"


class ProviderUnavailable(Exception):
    """The service failed or timed out. Another provider or a later try may work."""


class RateLimited(ProviderUnavailable):
    """We sent too many requests. Trying again at once would only make it worse."""


class RequestRefused(Exception):
    """The service answered, but cannot handle this request (for example, no road)."""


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
