import pytest
from fastapi import FastAPI

from emberlog_api.app.api.v1.routers import incident_audio, incidents
from emberlog_api.app.core import write_auth
from emberlog_api.app.core.settings import settings
from emberlog_api.app.db.pool import get_pool
from emberlog_api.app.db.repositories import incidents as incidents_repo

auth_app = FastAPI()
auth_app.include_router(incidents.router, prefix="/api/v1")
auth_app.include_router(incident_audio.router, prefix="/api/v1")
write_auth.install(auth_app)

WRITES = [
    ("POST", "/api/v1/incidents/", {"json": {"dispatched_at": "2026-12-18T08:00:00-07:00", "units": [], "channel": None, "incident_type": None, "address": None, "source_audio": "a", "transcript": None}}),
    ("PUT", "/api/v1/incidents/7/audio", {"content": b"x", "headers": {"Content-Type": "audio/ogg"}}),
    ("PUT", "/api/v1/incidents/7/location", {"json": {"address": "1 A St", "lat": 33.4, "lon": -112.0}}),
]


@pytest.fixture
def app(monkeypatch):
    async def no_pool():
        return None

    async def reads(**kwargs):
        return [], 0

    auth_app.dependency_overrides[get_pool] = no_pool
    monkeypatch.setattr(incidents_repo, "list_incidents", reads)
    yield auth_app
    auth_app.dependency_overrides = {}



@pytest.mark.anyio
@pytest.mark.parametrize(("method", "path", "kwargs"), WRITES)
async def test_writes_need_the_key(async_client, method, path, kwargs):
    for key in ("", "wrong-key", settings.api_write_key + "x"):
        request = {**kwargs, "headers": {**kwargs.get("headers", {}), "X-API-Key": key}}
        r = await async_client.request(method, path, **request)
        assert r.status_code == 401, (method, path, key)
        assert r.json()["error"]["code"] == "unauthorized"


@pytest.mark.anyio
@pytest.mark.parametrize(("method", "path", "kwargs"), WRITES)
async def test_no_configured_key_refuses_every_write(async_client, monkeypatch, method, path, kwargs):
    monkeypatch.setattr(settings, "api_write_key", "")
    request = {**kwargs, "headers": {**kwargs.get("headers", {}), "X-API-Key": ""}}
    r = await async_client.request(method, path, **request)
    assert r.status_code == 503
    assert r.json()["error"] == {
        "code": "writes_disabled",
        "message": "Writes are disabled: no write key is configured.",
        "details": {},
    }


@pytest.mark.anyio
async def test_reads_need_no_key(async_client, monkeypatch):
    monkeypatch.setattr(settings, "api_write_key", "")
    r = await async_client.get("/api/v1/incidents", headers={"X-API-Key": ""})
    assert r.status_code == 200


@pytest.mark.anyio
async def test_the_right_key_gets_through(async_client, monkeypatch):
    seen = []

    async def store(pool, **kwargs):
        seen.append(kwargs)
        return "not_found", None

    monkeypatch.setattr(incidents_repo, "set_inferred_location", store)
    path, kwargs = WRITES[2][1], WRITES[2][2]
    r = await async_client.put(path, **kwargs)
    assert r.status_code == 404  # past the check, into the route
    assert len(seen) == 1
