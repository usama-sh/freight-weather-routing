"""US place search from Photon, which allows search-as-you-type."""

from dataclasses import dataclass

from domain.routes import Point
from providers.http import ProviderUnavailable, get_json, new_client

CONTIGUOUS_US = "-125.0,24.3,-66.9,49.4"


@dataclass(frozen=True, slots=True)
class Place:
    label: str
    point: Point


class Photon:
    url = "https://photon.komoot.io/api/"

    def __init__(self) -> None:
        self._client = new_client(timeout_s=8)

    def search(self, query: str, limit: int = 5) -> list[Place]:
        # Ask for extra results, since some are dropped as foreign or duplicates.
        params = {"q": query, "limit": limit * 3, "lang": "en", "bbox": CONTIGUOUS_US}
        data = get_json(self._client, self.url, params)
        places: dict[str, Place] = {}
        try:
            for feature in data["features"]:
                properties = feature["properties"]
                if properties.get("countrycode") != "US":
                    continue
                lon, lat = feature["geometry"]["coordinates"]
                label = _label(properties)
                places.setdefault(label, Place(label, Point(lat, lon)))
        except (LookupError, TypeError, ValueError) as error:
            raise ProviderUnavailable("Unexpected response from Photon") from error
        return list(places.values())[:limit]


def _label(properties: dict[str, str]) -> str:
    street = " ".join(filter(None, [properties.get("housenumber"), properties.get("street")]))
    parts = [properties.get("name") or street, properties.get("city"), properties.get("state")]
    return ", ".join(dict.fromkeys(part for part in parts if part))
