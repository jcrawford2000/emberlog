"""The transcriber sends the API's write key on every request."""

from pathlib import Path

import httpx
import pytest

from emberlog.api.client import EmberlogAPIClient
from emberlog.io import api_sink


@pytest.mark.asyncio
async def test_client_sends_the_key_on_posts_and_puts() -> None:
    seen: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.headers.get("X-API-Key")))
        return httpx.Response(201, json={})

    client = EmberlogAPIClient(base_url="http://api/api/v1", api_key="k-123")
    client._client._transport = httpx.MockTransport(handler)
    try:
        await client._client.post("/incidents/", json={})
        await client._client.put("/incidents/1/audio", content=b"x", headers={"Content-Type": "audio/ogg"})
    finally:
        await client.close()
    assert seen == [("POST", "k-123"), ("PUT", "k-123")]


@pytest.mark.asyncio
async def test_sink_uses_the_configured_key(monkeypatch) -> None:
    keys: list[str] = []

    class Stop(Exception):
        pass

    def init(self, base_url, api_key, **kw):
        keys.append(api_key)
        raise Stop

    monkeypatch.setattr(api_sink.settings, "api_key", "from-env")
    monkeypatch.setattr(api_sink.EmberlogAPIClient, "__init__", init)
    with pytest.raises(Stop):
        await api_sink.ApiSink().process(
            transcript=None, incident={}, audio_path=Path("x.wav"), out_dir=Path("x")
        )
    assert keys == ["from-env"]
