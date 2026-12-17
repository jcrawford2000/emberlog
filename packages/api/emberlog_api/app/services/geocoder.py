"""Turn a dispatched address into coordinates with the Maricopa County geocoder.

The county's locator is forgiving: it happily returns "N 20th St & E Vista Ave"
with a score of 99 for "20th and West Vista Avenue", which is miles away. A pin in
the wrong place is worse than no pin, so a match only counts when every direction
and street type that was dispatched is also in the matched address, and when all
equally good matches are in the same place.
"""

import asyncio
import logging
import math
import re
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from fastapi import Request

from emberlog_api.app.core.settings import settings

log = logging.getLogger("emberlog_api.v1.services.geocoder")

GeocodeStatus = Literal["ok", "not_found", "error"]

MIN_SCORE = 91.0
# Matches scoring this close to the best one are treated as equally good.
TIE_SCORE_MARGIN = 0.5
# Equally good matches further apart than this are ambiguous.
MAX_TIE_DISTANCE_M = 500.0

# Exact locations only: "StreetName" matches are just somewhere on a street.
_EXACT_TYPES = {"PointAddress", "StreetAddress", "StreetInt"}

_DIRECTIONS = {"north": "N", "south": "S", "east": "E", "west": "W"}
_STREET_TYPES = {
    "avenue": "ave",
    "boulevard": "blvd",
    "circle": "cir",
    "court": "ct",
    "drive": "dr",
    "freeway": "fwy",
    "highway": "hwy",
    "lane": "ln",
    "loop": "loop",
    "parkway": "pkwy",
    "place": "pl",
    "road": "rd",
    "saint": "st",
    "street": "st",
    "terrace": "ter",
    "trail": "trl",
    "way": "way",
    "wy": "way",
}
_DIRECTION_CODES = set(_DIRECTIONS.values())
_STREET_TYPE_CODES = set(_STREET_TYPES.values())


@dataclass(frozen=True, slots=True)
class GeocodeResult:
    status: GeocodeStatus
    lat: float | None = None
    lon: float | None = None


NOT_FOUND = GeocodeResult("not_found")
ERROR = GeocodeResult("error")


def _directions_and_types(address: str) -> set[str]:
    """The directions and street types named in an address, in one spelling."""
    found: set[str] = set()
    for word in re.findall(r"[a-z]+", address.lower()):
        direction = _DIRECTIONS.get(word, word.upper())
        street_type = _STREET_TYPES.get(word, word)
        if direction in _DIRECTION_CODES:
            found.add(direction)
        elif street_type in _STREET_TYPE_CODES:
            found.add(street_type)
    return found


def _distance_m(a: dict[str, float], b: dict[str, float]) -> float:
    """Straight-line distance; a flat approximation is fine across one county."""
    metres_per_degree = 111_320
    dx = (a["x"] - b["x"]) * math.cos(math.radians(a["y"]))
    return math.hypot(dx, a["y"] - b["y"]) * metres_per_degree


def pick_match(address: str, candidates: list[dict[str, Any]]) -> GeocodeResult:
    """Choose the match we trust among the geocoder's candidates, if any."""
    wanted = _directions_and_types(address)
    trusted = [
        candidate
        for candidate in candidates
        if candidate["score"] >= MIN_SCORE
        and candidate["attributes"].get("Addr_type") in _EXACT_TYPES
        # The part before the comma is the street address; after it, city and ZIP.
        and wanted <= _directions_and_types(candidate["address"].split(",")[0])
    ]
    if not trusted:
        return NOT_FOUND
    top_score = max(candidate["score"] for candidate in trusted)
    tied = [c for c in trusted if top_score - c["score"] <= TIE_SCORE_MARGIN]
    # An address point is a known building; a street address is only estimated from
    # the block's number range, and can be off by half a mile on long rural blocks.
    tied = [c for c in tied if c["attributes"]["Addr_type"] == "PointAddress"] or tied
    best = tied[0]
    if any(
        _distance_m(best["location"], other["location"]) > MAX_TIE_DISTANCE_M
        for other in tied
    ):
        return NOT_FOUND
    return GeocodeResult("ok", lat=best["location"]["y"], lon=best["location"]["x"])


async def geocode_address(client: httpx.AsyncClient, address: str) -> GeocodeResult:
    """Look up one address. Never raises: an unreachable geocoder is an "error" result."""
    try:
        # httpx timeouts apply per step; this caps the whole lookup.
        async with asyncio.timeout(settings.geocoder_timeout_seconds):
            response = await client.get(
                settings.geocoder_url,
                params={
                    "SingleLine": address,
                    "outFields": "Addr_type",
                    "outSR": 4326,
                    "maxLocations": 10,
                    "f": "json",
                },
            )
        response.raise_for_status()
        body = response.json()
        # ArcGIS reports its own failures with HTTP 200 and an "error" object.
        if "candidates" not in body:
            raise ValueError(f"unexpected geocoder response: {str(body)[:200]}")
        return pick_match(address, body["candidates"])
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError) as exc:
        log.warning("Geocoding failed for %r: %r", address, exc)
        return ERROR


async def geocode_incident(
    client: httpx.AsyncClient, address: str | None
) -> GeocodeResult | None:
    """Locate a new incident. None when there is nothing to look up or lookups are off."""
    if not settings.geocoder_url or not address or not address.strip():
        return None
    return await geocode_address(client, address.strip())


def get_geocoder_client(request: Request) -> httpx.AsyncClient:
    """FastAPI dependency: the HTTP client opened in the app lifespan."""
    return request.app.state.geocoder_client
