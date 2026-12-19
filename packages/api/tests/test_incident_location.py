from emberlog_api.app.core import write_auth
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI

from emberlog_api.app.api.v1.routers import incidents, sse
from emberlog_api.app.api.v1.routers.sse import build_dispatch_incident_updated_event
from emberlog_api.app.db.pool import get_pool
from emberlog_api.app.db.repositories import incidents as incidents_repo
from emberlog_api.models.incident import IncidentOut

location_app = FastAPI()
location_app.include_router(incidents.router, prefix="/api/v1")
write_auth.install(location_app)

BODY = {"address": "1110 N Dysart Rd", "lat": 33.4612, "lon": -112.3415}


def _incident(**overrides) -> IncidentOut:
    base = dict(
        id=7,
        dispatched_at=datetime(2026, 12, 10, 8, 0),
        units=["E281"],
        channel="K-Deck 2",
        incident_type="Medical",
        address="1110 N Isart Rd",
        source_audio="call.wav",
        transcript="...",
        created_at=datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc),
        geocode_status="not_found",
    )
    base.update(overrides)
    return IncidentOut(**base)


class FakeStore:
    """incident id -> geocode_status as stored."""

    def __init__(self):
        self.status = {7: "not_found", 8: "ok", 9: "inferred", 10: "error", 11: None}
        self.calls: list[dict] = []

    async def set_inferred_location(self, pool, *, incident_id, address, lat, lon):
        self.calls.append(dict(id=incident_id, address=address, lat=lat, lon=lon))
        if incident_id not in self.status:
            return "not_found", None
        if self.status[incident_id] == "ok":
            return "geocoded", None
        self.status[incident_id] = "inferred"
        return "updated", _incident(
            id=incident_id,
            geocode_status="inferred",
            lat=lat,
            lon=lon,
            inferred_address=address,
        )


@pytest.fixture
def store(monkeypatch):
    s = FakeStore()

    async def override_pool():
        return None

    location_app.dependency_overrides[get_pool] = override_pool
    monkeypatch.setattr(incidents_repo, "set_inferred_location", s.set_inferred_location)
    yield s
    location_app.dependency_overrides = {}


@pytest.fixture
def published(monkeypatch):
    events: list[IncidentOut] = []

    async def capture(incident):
        events.append(incident)

    monkeypatch.setattr(incidents, "publish_dispatch_incident_updated", capture)
    return events


@pytest.fixture
def app():
    return location_app


@pytest.mark.anyio
@pytest.mark.parametrize("incident_id", [7, 9, 10, 11])
async def test_put_sets_inferred_location(async_client, store, published, incident_id):
    r = await async_client.put(f"/api/v1/incidents/{incident_id}/location", json=BODY)
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == incident_id
    assert body["geocode_status"] == "inferred"
    assert body["inferred_address"] == BODY["address"]
    assert (body["lat"], body["lon"]) == (BODY["lat"], BODY["lon"])
    # What was heard is kept.
    assert body["address"] == "1110 N Isart Rd"
    assert [e.id for e in published] == [incident_id]


@pytest.mark.anyio
async def test_put_is_repeatable(async_client, store, published):
    for _ in range(2):
        r = await async_client.put("/api/v1/incidents/7/location", json=BODY)
        assert r.status_code == 200
    assert len(store.calls) == 2


@pytest.mark.anyio
async def test_put_never_replaces_a_geocoded_location(async_client, store, published):
    r = await async_client.put("/api/v1/incidents/8/location", json=BODY)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "already_geocoded"
    assert store.status[8] == "ok"
    assert published == []


@pytest.mark.anyio
async def test_put_unknown_incident(async_client, store, published):
    r = await async_client.put("/api/v1/incidents/404/location", json=BODY)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "incident_not_found"
    assert published == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("lat", "lon"),
    [(40.7128, -74.006), (33.4, -109.0), (31.0, -112.0), (0.0, 0.0)],
)
async def test_put_rejects_coordinates_outside_region(
    async_client, store, published, lat, lon
):
    r = await async_client.put(
        "/api/v1/incidents/7/location", json={**BODY, "lat": lat, "lon": lon}
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "location_out_of_region"
    assert store.calls == []
    assert published == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    "body",
    [
        {"lat": 33.46, "lon": -112.34},
        {**BODY, "address": ""},
        {**BODY, "lat": "north"},
        {**BODY, "lat": 95.0},
    ],
)
async def test_put_rejects_invalid_body(async_client, store, published, body):
    r = await async_client.put("/api/v1/incidents/7/location", json=body)
    assert r.status_code == 422
    assert store.calls == []


def test_updated_event_carries_the_whole_incident():
    incident = _incident(
        geocode_status="inferred", lat=33.46, lon=-112.34, inferred_address="1110 N Dysart Rd"
    )
    when = datetime(2026, 12, 10, 15, 0, 9, tzinfo=timezone.utc)
    event = build_dispatch_incident_updated_event(incident, occurred_at=when)
    assert event["event_type"] == "dispatch.incident.updated"
    assert event["schema_version"] == "1.0.0"
    assert event["timestamp"] == "2026-12-10T15:00:09Z"
    assert event["source"] == {"module": "emberlog-api", "instance": "api"}
    assert event["payload"] == incident.model_dump(mode="json")
    assert event["payload"]["dispatched_at"] == "2026-12-10T08:00:00-07:00"


@pytest.mark.anyio
async def test_updated_event_reaches_dispatch_subscribers():
    import asyncio

    queue: asyncio.Queue = asyncio.Queue()
    filters = sse._validate_filters(
        domain="dispatch", event_type=None, system=None, site=None
    )
    sse.subscribers[queue] = sse._Subscriber(queue=queue, stream="events", filters=filters)
    try:
        await sse.publish_dispatch_incident_updated(
            _incident(geocode_status="inferred", lat=33.46, lon=-112.34, inferred_address="x")
        )
        event = queue.get_nowait()
        assert event["event_type"] == "dispatch.incident.updated"
        assert event["payload"]["id"] == 7
    finally:
        sse.subscribers.pop(queue, None)
