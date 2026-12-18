"""Distance, and the county geocoder that has the final say on whether an address exists."""

from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

GEOCODER = (
    "https://gis.maricopa.gov/arcgis/rest/services/Geocode/"
    "MaricopaCountyGeocodeService/GeocodeServer/findAddressCandidates"
)
MIN_SCORE = 91
SAME_STREET_KM = 3.0  # further than this, it is another street with the same name
Point = tuple[float, float]


def distance_km(a: Point, b: Point) -> float:
    """Flat approximation; plenty for tens of kilometres around Phoenix."""
    return math.hypot((a[0] - b[0]) * 111.0, (a[1] - b[1]) * 111.0 * math.cos(math.radians(33.5)))


class Geocoder:
    """Looks addresses up one at a time and remembers the answers in a file."""

    def __init__(self, cache_path: Path):
        self.cache_path = cache_path
        self.cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}

    def save(self) -> None:
        self.cache_path.write_text(json.dumps(self.cache))

    def candidates(self, text: str) -> list[dict]:
        if text not in self.cache:
            query = urlencode(
                {"SingleLine": text, "f": "json", "outFields": "Addr_type", "outSR": 4326, "maxLocations": 10}
            )
            for attempt in range(3):
                try:
                    with urlopen(f"{GEOCODER}?{query}", timeout=15) as response:
                        found = json.load(response).get("candidates", [])
                    break
                except OSError:
                    if attempt == 2:
                        raise
                    time.sleep(1)
            self.cache[text] = [
                {
                    "address": c["address"],
                    "type": c["attributes"]["Addr_type"],
                    "point": [round(c["location"]["y"], 6), round(c["location"]["x"], 6)],
                }
                for c in found
                if c["score"] >= MIN_SCORE
            ]
        return self.cache[text]

    def house(self, address: str, zip_code: str, near: Point) -> Point | None:
        """
        Where this exact house number and street is, or None if the county doesn't know it.

        The county still files some areas under an old ZIP (the city of Maricopa is 85239
        there, 85138 in the Census), so when the ZIP finds nothing, try without it and keep
        the match closest to where the street should be.
        """
        hits = self.candidates(f"{address}, {zip_code}") if zip_code else []
        points = [
            tuple(hit["point"])
            for hit in hits or self.candidates(address)
            if hit["type"] in ("PointAddress", "StreetAddress")
            and hit["address"].split(",")[0].strip().lower() == address.lower()
        ]
        closest = min(points, key=lambda p: distance_km(p, near), default=None)
        return closest if closest and distance_km(closest, near) <= SAME_STREET_KM else None

    def crossing(self, first: str, second: str) -> list[Point]:
        """Every place the two streets meet."""
        names = [significant(first), significant(second)]
        return [
            tuple(hit["point"])
            for hit in self.candidates(f"{first} and {second}")
            if hit["type"] == "StreetInt" and all(n in significant(hit["address"]) for n in names)
        ]


def significant(street: str) -> str:
    """The name alone: "W Lower Buckeye Rd" -> "lower buckeye", "I-10" -> "i 10"."""
    words = re.sub(r"[^a-z0-9 ]", " ", street.lower()).split()
    if len(words) > 1 and words[0] in "nsew":
        words = words[1:]
    if len(words) > 1 and words[-1] in {"st", "ave", "rd", "dr", "blvd", "ln", "way", "wy", "pl", "ct", "cir", "pkwy", "trl", "hwy"}:
        words = words[:-1]
    return " ".join(words)
