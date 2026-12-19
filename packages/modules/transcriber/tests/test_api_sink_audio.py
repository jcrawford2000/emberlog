from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

from emberlog.config.config import get_settings
from emberlog.io import api_sink
from emberlog.io.api_sink import ApiSink, clip_window
from emberlog.io.audio_clip import encode_opus_clip

SAMPLE_WAV = next(Path(__file__).parent.glob("*.wav"))
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def _duration(data: bytes, tmp_path: Path) -> float:
    clip = tmp_path / "clip.ogg"
    clip.write_bytes(data)
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(clip)],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(out.stdout.strip())


# --- encoding ---------------------------------------------------------------


@needs_ffmpeg
def test_encode_whole_recording_is_ogg_opus(tmp_path) -> None:
    data = encode_opus_clip(SAMPLE_WAV)
    assert data[:4] == b"OggS"
    assert b"OpusHead" in data[:200]
    assert data and len(data) < SAMPLE_WAV.stat().st_size


@needs_ffmpeg
def test_encode_window(tmp_path) -> None:
    data = encode_opus_clip(SAMPLE_WAV, start=1.0, length=2.0)
    assert _duration(data, tmp_path) == pytest.approx(2.0, abs=0.1)


@needs_ffmpeg
def test_encode_missing_file_raises(tmp_path) -> None:
    with pytest.raises(RuntimeError):
        encode_opus_clip(tmp_path / "nope.wav")


# --- clip window --------------------------------------------------------------


def test_clip_window_from_transmission() -> None:
    assert clip_window({"transmission": {"pos": 3.5, "len": 12.25}}) == (3.5, 12.25)


@pytest.mark.parametrize("incident", [{}, {"transmission": None}, {"transmission": {"pos": 1}}])
def test_clip_window_whole_recording(incident) -> None:
    assert clip_window(incident) == (None, None)


# --- sink -----------------------------------------------------------------------


INCIDENT = {
    "dispatched_at": "2026-12-10T10:00:00",
    "source_audio": str(SAMPLE_WAV),
    "special_call": False,
    "units": ["E1"],
    "channel": "K-Deck 1",
    "incident_type": "Brush Fire",
    "address": "100 Main St",
    "cleaned_text": "text",
    "transmission": {"pos": 0.5, "len": 1.5},
}


class FakeApi:
    """Stands in for the API: records requests, answers PUTs from a script."""

    def __init__(self, put_statuses: list[int | Exception]):
        self.put_statuses = list(put_statuses)
        self.puts: list[httpx.Request] = []
        self.posts: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            self.posts.append(request)
            return httpx.Response(
                201,
                json={
                    "id": 42,
                    "created_at": "2026-12-10T17:00:00Z",
                    "links": {"self": {"_url": "http://api/incidents/42"}},
                },
            )
        self.puts.append(request)
        outcome = self.put_statuses.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return httpx.Response(outcome, json={})


@pytest.fixture
def fake_api(monkeypatch):
    def install(put_statuses):
        api = FakeApi(put_statuses)
        real_init = api_sink.EmberlogAPIClient.__init__

        def init(self, base_url, api_key, **kw):
            real_init(self, base_url, api_key, **kw)
            self._client._transport = httpx.MockTransport(api.handler)

        monkeypatch.setattr(api_sink.EmberlogAPIClient, "__init__", init)
        monkeypatch.setattr(api_sink.asyncio, "sleep", _no_sleep)
        return api

    return install


async def _no_sleep(_s):
    return None


async def _run_sink(audio_path: Path = SAMPLE_WAV):
    return await ApiSink().process(
        transcript=None, incident=dict(INCIDENT), audio_path=audio_path, out_dir=Path("x")
    )


@needs_ffmpeg
@pytest.mark.asyncio
async def test_sink_uploads_the_dispatch_clip(fake_api, tmp_path) -> None:
    api = fake_api([201])
    res = await _run_sink()
    assert res.ok and res.extra["audio_uploaded"] is True
    (put,) = api.puts
    assert put.url.path.endswith("/incidents/42/audio")
    assert put.headers["content-type"] == "audio/ogg"
    assert _duration(put.content, tmp_path) == pytest.approx(1.5, abs=0.1)


@needs_ffmpeg
@pytest.mark.asyncio
async def test_sink_retries_server_errors(fake_api) -> None:
    api = fake_api([503, httpx.ConnectError("down"), 201])
    res = await _run_sink()
    assert res.extra["audio_uploaded"] is True
    assert len(api.puts) == 3


@needs_ffmpeg
@pytest.mark.asyncio
async def test_sink_gives_up_after_attempts(fake_api) -> None:
    api = fake_api([500, 500, 500])
    res = await _run_sink()
    assert res.ok and res.extra["audio_uploaded"] is False
    assert len(api.puts) == get_settings().audio_upload_attempts


@needs_ffmpeg
@pytest.mark.asyncio
async def test_sink_does_not_retry_client_errors(fake_api) -> None:
    api = fake_api([404])
    res = await _run_sink()
    assert res.ok and res.extra["audio_uploaded"] is False
    assert len(api.puts) == 1


@pytest.mark.asyncio
async def test_sink_encode_failure_keeps_incident(fake_api, tmp_path) -> None:
    api = fake_api([])
    res = await _run_sink(tmp_path / "missing.wav")
    assert res.ok and res.extra["audio_uploaded"] is False
    assert res.extra["rowid"] == "42"
    assert api.puts == []


@pytest.mark.asyncio
async def test_sink_upload_disabled(fake_api, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "audio_upload_enabled", False)
    api = fake_api([])
    res = await _run_sink()
    assert res.ok and res.extra["audio_uploaded"] is False
    assert api.puts == []


# --- incident payload -------------------------------------------------------


@pytest.mark.asyncio
async def test_sink_forwards_parsed(fake_api, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "audio_upload_enabled", False)
    api = fake_api([])
    incident = dict(INCIDENT, parsed={"stage_for_pd": True, "incident_code": "962"})
    await ApiSink().process(
        transcript=None, incident=incident, audio_path=SAMPLE_WAV, out_dir=Path("x")
    )
    (post,) = api.posts
    assert json.loads(post.content)["parsed"] == {"stage_for_pd": True, "incident_code": "962"}


@pytest.mark.asyncio
async def test_sink_sends_empty_parsed_when_missing(fake_api, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "audio_upload_enabled", False)
    api = fake_api([])
    await _run_sink()
    (post,) = api.posts
    assert json.loads(post.content)["parsed"] == {}


@pytest.mark.asyncio
async def test_sink_sends_raw_text_as_original(fake_api, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "audio_upload_enabled", False)
    api = fake_api([])
    incident = dict(INCIDENT, original_text="raw asr text", cleaned_text="cleaned text")
    await ApiSink().process(
        transcript=None, incident=incident, audio_path=SAMPLE_WAV, out_dir=Path("x")
    )
    body = json.loads(api.posts[0].content)
    assert body["original_text"] == "raw asr text"
    assert body["transcript"] == "cleaned text"


@pytest.mark.asyncio
async def test_sink_falls_back_to_cleaned_text_without_original(fake_api, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "audio_upload_enabled", False)
    api = fake_api([])
    await _run_sink()
    assert json.loads(api.posts[0].content)["original_text"] == "text"
