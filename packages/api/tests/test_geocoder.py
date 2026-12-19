"""Candidates below are trimmed from real Maricopa County geocoder responses."""

from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI

from emberlog_api.app.api.v1.routers import incidents
from emberlog_api.app.core.settings import settings
from emberlog_api.app.db.pool import get_pool
from emberlog_api.app.db.repositories import incidents as incidents_repo
from emberlog_api.app.services.geocoder import (
    ERROR,
    NOT_FOUND,
    GeocodeResult,
    geocode_address,
    geocode_incident,
    get_geocoder_client,
    pick_match,
)


def candidate(address, score=100.0, kind="PointAddress", lat=33.45, lon=-112.0):
    return {
        "address": address,
        "score": score,
        "location": {"x": lon, "y": lat},
        "attributes": {"Addr_type": kind},
    }


def test_exact_address_is_located():
    match = candidate("3255 E ROOSEVELT ST, PHOENIX, AZ, 85008", lat=33.458, lon=-112.011)
    assert pick_match("3255 E Roosevelt St", [match]) == GeocodeResult("ok", 33.458, -112.011)


@pytest.mark.parametrize(
    ("dispatched", "matched", "score"),
    [
        ("212 W Osborne Rd", "212 W OSBORN RD, PHOENIX, AZ, 85013", 93.79),
        ("14960 N 78th Way", "14960 N 78th Wy, 85260", 100),
        ("3716 W St John Rd", "3716 W Saint John Rd, 85308", 100),
        ("2139 S Cholla", "2139 S CHOLLA, MESA, AZ, 85202", 100),
        ("43rd Avenue and Broadway Road", "S 43rd Ave & W Broadway Rd, 85041", 99.58),
    ],
)
def test_spelling_differences_still_match(dispatched, matched, score):
    kind = "StreetInt" if "&" in matched else "StreetAddress"
    assert pick_match(dispatched, [candidate(matched, score, kind)]).status == "ok"


@pytest.mark.parametrize(
    ("dispatched", "matched", "score", "kind"),
    [
        # wrong direction, miles away, despite the high score
        ("20th and West Vista Avenue", "N 20th St & E Vista Ave, 85020", 98.96, "StreetInt"),
        ("450 S Gilbert Rd", "450 N GILBERT RD, GILBERT, AZ, 85234", 93, "PointAddress"),
        # wrong street type
        ("300 S 9th St", "300 S 9th Ave, 85007", 96, "StreetAddress"),
        # somewhere on the street, not the address
        ("11 W Mescal St", "W Mescal St, 85029", 95, "StreetName"),
        # a different street altogether
        ("1311 N Forge St", "1311 N Forest St, 85203", 90.4, "StreetAddress"),
    ],
)
def test_untrustworthy_matches_are_refused(dispatched, matched, score, kind):
    assert pick_match(dispatched, [candidate(matched, score, kind)]) == NOT_FOUND


def test_no_candidates_is_not_found():
    assert pick_match("802 N Rule St", []) == NOT_FOUND


def test_equally_good_matches_in_different_places_are_ambiguous():
    candidates = [
        candidate("N 10th St & E Main St, 85201", 99, "StreetInt", lat=33.41),
        candidate("N 10th St & E Main St, 85326", 99, "StreetInt", lat=33.60),
    ]
    assert pick_match("10th Street and Main Street", candidates) == NOT_FOUND


def test_address_point_beats_a_street_estimate_elsewhere():
    candidates = [
        candidate("3701 W Yucca St, 85029", kind="StreetAddress", lat=33.589, lon=-112.124),
        candidate("3701 W YUCCA ST, PHOENIX, AZ, 85029", lat=33.5873, lon=-112.1386),
    ]
    assert pick_match("3701 W Yucca St", candidates) == GeocodeResult("ok", 33.5873, -112.1386)


def client_returning(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def unreachable(request):
    raise httpx.ConnectError("down")


@pytest.mark.anyio
@pytest.mark.parametrize(
    "handler",
    [
        unreachable,
        lambda request: httpx.Response(503),
        lambda request: httpx.Response(200, text="<html>maintenance</html>"),
        lambda request: httpx.Response(200, json={"error": {"code": 500}}),
    ],
)
async def test_geocoder_failures_become_error(handler):
    async with client_returning(handler) as client:
        assert await geocode_address(client, "1 E Main St") == ERROR


@pytest.mark.anyio
async def test_slow_geocoder_is_cut_off(monkeypatch):
    import asyncio

    async def slow(request):
        await asyncio.sleep(5)

    monkeypatch.setattr(settings, "geocoder_timeout_seconds", 0.05)
    async with client_returning(slow) as client:
        assert await geocode_address(client, "1 E Main St") == ERROR


@pytest.mark.anyio
async def test_nothing_is_sent_without_an_address_or_geocoder(monkeypatch):
    def fail(request):
        raise AssertionError("no request expected")

    async with client_returning(fail) as client:
        assert await geocode_incident(client, None) is None
        assert await geocode_incident(client, "  ") is None
        monkeypatch.setattr(settings, "geocoder_url", "")
        assert await geocode_incident(client, "1 E Main St") is None


FOUND = {"candidates": [candidate("1402 E ROOSEVELT ST, PHOENIX, AZ, 85006", lat=33.4585, lon=-112.0506)]}


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("handler", "expected"),
    [
        (lambda request: httpx.Response(200, json=FOUND), ("ok", 33.4585, -112.0506)),
        (unreachable, ("error", None, None)),
    ],
)
async def test_new_incident_is_stored_and_published_with_its_location(
    monkeypatch, write_key, handler, expected
):
    stored, published = [], []

    async def fake_insert(pool, payload, geocoded, **_):
        stored.append((geocoded.status, geocoded.lat, geocoded.lon))
        return {"id": 42, "created_at": datetime(2026, 12, 16, tzinfo=UTC)}

    async def fake_publish(incident):
        published.append((incident.geocode_status, incident.lat, incident.lon))

    monkeypatch.setattr(incidents_repo, "insert_incident", fake_insert)
    monkeypatch.setattr(incidents, "publish_dispatch_incident_created", fake_publish)

    async with client_returning(handler) as geocoder_client:
        app = FastAPI()
        app.include_router(incidents.router, prefix="/api/v1")
        app.dependency_overrides[get_pool] = lambda: None
        app.dependency_overrides[get_geocoder_client] = lambda: geocoder_client
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers={"X-API-Key": write_key},
        ) as api:
            response = await api.post(
                "/api/v1/incidents/",
                json={
                    "dispatched_at": "2026-12-16T10:43:25",
                    "units": ["Engine 9"],
                    "channel": "K-Deck 3",
                    "incident_type": "Structure Fire",
                    "address": "1402 E Roosevelt St",
                    "source_audio": "call_42.wav",
                    "transcript": "Engine 9 structure fire",
                },
            )
    assert response.status_code == 201
    assert response.json()["links"]["self"]["_url"].endswith("/api/v1/incidents/42")
    assert stored == published == [expected]
