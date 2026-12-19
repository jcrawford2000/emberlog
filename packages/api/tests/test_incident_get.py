from datetime import datetime, timezone

import pytest
from fastapi import FastAPI

from emberlog_api.app.api.v1.routers import incidents
from emberlog_api.app.db.pool import get_pool
from emberlog_api.app.db.repositories import incidents as incidents_repo
from emberlog_api.models.incident import IncidentOut

get_app = FastAPI()
get_app.include_router(incidents.router, prefix="/api/v1")


@pytest.fixture
def app(monkeypatch):
    async def no_pool():
        return None

    async def select(pool, incident_id):
        if incident_id != 7:
            raise incidents_repo.IncidentNotFound(f"Incident {incident_id} not found")
        return IncidentOut(
            id=7,
            dispatched_at=datetime(2026, 12, 18, 8, 0),
            units=["Engine 9"],
            channel="K-Deck 3",
            incident_type="Structure Fire",
            address="1402 E Roosevelt St",
            source_audio="a.wav",
            transcript="",
            created_at=datetime(2026, 12, 18, 15, 0, tzinfo=timezone.utc),
        )

    get_app.dependency_overrides[get_pool] = no_pool
    monkeypatch.setattr(incidents_repo, "select_incident", select)
    yield get_app
    get_app.dependency_overrides = {}


@pytest.mark.anyio
async def test_get_known_incident(async_client):
    r = await async_client.get("/api/v1/incidents/7")
    assert r.status_code == 200
    assert r.json()["id"] == 7


@pytest.mark.anyio
async def test_get_unknown_incident_is_404(async_client):
    r = await async_client.get("/api/v1/incidents/999999")
    assert r.status_code == 404
    assert r.json() == {
        "error": {"code": "incident_not_found", "message": "Incident 999999 not found.", "details": {}}
    }
