from emberlog_api.app.core import write_auth
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI

from emberlog_api.app.api.v1.routers import incident_audio
from emberlog_api.app.api.v1.routers.incident_audio import parse_byte_range
from emberlog_api.app.core.settings import settings
from emberlog_api.app.db.pool import get_pool
from emberlog_api.app.db.repositories import incident_audio as audio_repo
from emberlog_api.models.incident_audio import IncidentAudioOut

audio_app = FastAPI()
audio_app.include_router(incident_audio.router, prefix="/api/v1")
write_auth.install(audio_app)

CLIP = bytes(range(256)) * 4  # 1024 bytes
KNOWN_INCIDENTS = {7}


class FakeStore:
    def __init__(self):
        self.clips: dict[int, tuple[str, bytes]] = {}
        self.retention_seen: list[int] = []

    async def upsert(self, pool, *, incident_id, content_type, data, retention_days):
        self.retention_seen.append(retention_days)
        if incident_id not in KNOWN_INCIDENTS:
            return None
        self.clips[incident_id] = (content_type, data)
        return IncidentAudioOut(
            incident_id=incident_id,
            content_type=content_type,
            byte_size=len(data),
            created_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
        )

    async def select(self, pool, *, incident_id, retention_days):
        self.retention_seen.append(retention_days)
        return self.clips.get(incident_id)


@pytest.fixture
def store(monkeypatch):
    s = FakeStore()

    async def override_pool():
        return None

    audio_app.dependency_overrides[get_pool] = override_pool
    monkeypatch.setattr(audio_repo, "upsert_incident_audio", s.upsert)
    monkeypatch.setattr(audio_repo, "select_incident_audio", s.select)
    yield s
    audio_app.dependency_overrides = {}


@pytest.fixture
def app():
    return audio_app


# --- upload ---------------------------------------------------------------


@pytest.mark.anyio
async def test_put_stores_clip(async_client, store):
    r = await async_client.put(
        "/api/v1/incidents/7/audio",
        content=CLIP,
        headers={"Content-Type": "audio/ogg; codecs=opus"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["incident_id"] == 7
    assert body["content_type"] == "audio/ogg"
    assert body["byte_size"] == len(CLIP)
    assert store.clips[7] == ("audio/ogg", CLIP)
    assert store.retention_seen == [settings.incident_audio_retention_days]


@pytest.mark.anyio
async def test_put_unknown_incident_is_404(async_client, store):
    r = await async_client.put(
        "/api/v1/incidents/99/audio", content=CLIP, headers={"Content-Type": "audio/ogg"}
    )
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "incident_not_found"


@pytest.mark.anyio
async def test_put_rejects_other_content_types(async_client, store):
    r = await async_client.put(
        "/api/v1/incidents/7/audio", content=CLIP, headers={"Content-Type": "audio/wav"}
    )
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_media_type"
    assert store.clips == {}


@pytest.mark.anyio
async def test_put_rejects_empty_body(async_client, store):
    r = await async_client.put(
        "/api/v1/incidents/7/audio", content=b"", headers={"Content-Type": "audio/ogg"}
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "empty_body"


@pytest.mark.anyio
async def test_put_rejects_oversized_clip(async_client, store, monkeypatch):
    monkeypatch.setattr(settings, "incident_audio_max_bytes", 100)
    r = await async_client.put(
        "/api/v1/incidents/7/audio", content=CLIP, headers={"Content-Type": "audio/ogg"}
    )
    assert r.status_code == 413
    assert r.json()["error"]["details"]["max_bytes"] == 100
    assert store.clips == {}


# --- playback -------------------------------------------------------------


@pytest.mark.anyio
async def test_get_missing_clip_is_404(async_client, store):
    r = await async_client.get("/api/v1/incidents/7/audio")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "audio_not_found"


@pytest.mark.anyio
async def test_get_whole_clip(async_client, store):
    store.clips[7] = ("audio/ogg", CLIP)
    r = await async_client.get("/api/v1/incidents/7/audio")
    assert r.status_code == 200
    assert r.content == CLIP
    assert r.headers["content-type"] == "audio/ogg"
    assert r.headers["accept-ranges"] == "bytes"
    assert r.headers["content-length"] == str(len(CLIP))


@pytest.mark.anyio
async def test_get_byte_range(async_client, store):
    store.clips[7] = ("audio/ogg", CLIP)
    r = await async_client.get("/api/v1/incidents/7/audio", headers={"Range": "bytes=10-19"})
    assert r.status_code == 206
    assert r.content == CLIP[10:20]
    assert r.headers["content-range"] == f"bytes 10-19/{len(CLIP)}"


@pytest.mark.anyio
async def test_get_unsatisfiable_range_is_416(async_client, store):
    store.clips[7] = ("audio/ogg", CLIP)
    r = await async_client.get(
        "/api/v1/incidents/7/audio", headers={"Range": f"bytes={len(CLIP)}-"}
    )
    assert r.status_code == 416
    assert r.headers["content-range"] == f"bytes */{len(CLIP)}"


# --- range parsing --------------------------------------------------------


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (None, None),
        ("", None),
        ("bytes=0-", (0, 99)),
        ("bytes=0-0", (0, 0)),
        ("bytes=50-", (50, 99)),
        ("bytes=10-500", (10, 99)),  # end clamped to the body
        ("bytes=-10", (90, 99)),  # suffix: last 10 bytes
        ("bytes=-500", (0, 99)),  # suffix longer than the body
        ("bytes=100-", False),  # starts past the end
        ("bytes=-0", False),
        ("bytes=20-10", None),  # malformed: serve everything
        ("bytes=0-1,5-6", None),  # multiple ranges: serve everything
        ("items=0-1", None),
        ("bytes=-", None),
    ],
)
def test_parse_byte_range(header, expected):
    assert parse_byte_range(header, 100) == expected
