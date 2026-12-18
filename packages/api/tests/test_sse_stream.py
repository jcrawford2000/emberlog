import json
from datetime import UTC, datetime

import anyio
import pytest
from fastapi import FastAPI

from emberlog_api.app.api.v1.routers import sse
from emberlog_api.models.incident import IncidentOut

sse_app = FastAPI()
sse_app.include_router(sse.router, prefix="/api/v1")


@pytest.fixture(autouse=True)
def clear_sse_state():
    sse.subscribers.clear()
    yield
    sse.subscribers.clear()


@pytest.fixture
def app():
    return sse_app


def _event_fixture(*, event_type: str, system: str, site: str) -> dict:
    return {
        "event_id": "7f006c17-df7e-4978-b606-66c9ca69f7f7",
        "event_type": event_type,
        "schema_version": "1.0.0",
        "timestamp": "2026-03-04T12:00:00Z",
        "source": {
            "module": "emberlog-api",
            "instance": "trunk-recorder",
            "system": system,
        },
        "payload": {
            "system": system,
            "site": site,
            "call_id": "1_4499_1771215827",
        },
    }


class _FakeRequest:
    def __init__(self) -> None:
        self.disconnected = False

    async def is_disconnected(self) -> bool:
        return self.disconnected


async def _read_one_sse_event(response, timeout_s: float = 1.5) -> tuple[str, str]:
    with anyio.fail_after(timeout_s):
        chunk = await anext(response.body_iterator)
    decoded = chunk.decode("utf-8").strip().splitlines()
    if len(decoded) < 2:
        raise AssertionError(f"unexpected sse chunk: {decoded}")
    return decoded[0], decoded[1]


async def _open_stream(*, domain=None, event_type=None, system=None, site=None):
    request = _FakeRequest()
    if event_type is None:
        event_types = None
    elif isinstance(event_type, str):
        event_types = [event_type]
    else:
        event_types = event_type
    response = await sse.stream_events(
        request=request,
        domain=domain,
        event_type=event_types,
        system=system,
        site=site,
    )
    return request, response


async def _close_stream(request: _FakeRequest) -> None:
    request.disconnected = True
    await anyio.sleep(0)


@pytest.mark.anyio
async def test_sse_route_returns_event_and_data_lines():
    event = _event_fixture(
        event_type="traffic.call.started", system="PRWC", site="J"
    )
    request, response = await _open_stream()
    await sse.publish_event(event)
    event_line, data_line = await _read_one_sse_event(response)
    await _close_stream(request)

    assert event_line == "event: traffic.call.started"
    assert data_line.startswith("data: ")
    body = json.loads(data_line.removeprefix("data: "))
    assert body["event_id"] == event["event_id"]


@pytest.mark.anyio
async def test_sse_filter_by_domain():
    event = _event_fixture(
        event_type="system.site.decode_rate.updated", system="PRWC", site="J"
    )
    request, response = await _open_stream(domain="system")
    await sse.publish_event(event)
    event_line, _ = await _read_one_sse_event(response)
    await _close_stream(request)

    assert event_line == "event: system.site.decode_rate.updated"


@pytest.mark.anyio
async def test_sse_filter_by_event_type():
    event = _event_fixture(
        event_type="traffic.call.ended", system="PRWC", site="J"
    )
    request, response = await _open_stream(event_type=["traffic.call.ended"])
    await sse.publish_event(event)
    event_line, _ = await _read_one_sse_event(response)
    await _close_stream(request)

    assert event_line == "event: traffic.call.ended"


@pytest.mark.anyio
async def test_sse_filter_by_multiple_event_types():
    started_event = _event_fixture(
        event_type="traffic.call.started", system="PRWC", site="J"
    )
    ended_event = _event_fixture(event_type="traffic.call.ended", system="PRWC", site="J")
    system_event = _event_fixture(
        event_type="system.site.decode_rate.updated", system="PRWC", site="J"
    )
    request, response = await _open_stream(
        event_type=[
            "system.site.decode_rate.updated",
            "traffic.call.started",
            "traffic.call.ended",
        ]
    )
    await sse.publish_event(started_event)
    await sse.publish_event(system_event)
    await sse.publish_event(ended_event)
    event_line_one, _ = await _read_one_sse_event(response)
    event_line_two, _ = await _read_one_sse_event(response)
    event_line_three, _ = await _read_one_sse_event(response)
    await _close_stream(request)

    assert {event_line_one, event_line_two, event_line_three} == {
        "event: traffic.call.started",
        "event: system.site.decode_rate.updated",
        "event: traffic.call.ended",
    }


@pytest.mark.anyio
async def test_multiple_subscribers_receive_same_event():
    event = _event_fixture(
        event_type="traffic.call.started", system="PRWC", site="J"
    )
    request_one, response_one = await _open_stream()
    request_two, response_two = await _open_stream()
    await sse.publish_event(event)
    event_line_one, _ = await _read_one_sse_event(response_one)
    event_line_two, _ = await _read_one_sse_event(response_two)
    await _close_stream(request_one)
    await _close_stream(request_two)

    assert event_line_one == "event: traffic.call.started"
    assert event_line_two == "event: traffic.call.started"


@pytest.mark.anyio
async def test_invalid_filter_returns_400(async_client):
    response = await async_client.get("/api/v1/sse", params={"domain": "invalid"})
    assert response.status_code == 400


@pytest.mark.anyio
async def test_dispatch_incident_created_publishes_canonical_event():
    incident = IncidentOut(
        id=42,
        dispatched_at=datetime(2026, 5, 29, 10, 43, 25, tzinfo=UTC),
        special_call=False,
        units=["Engine 9"],
        channel="K-Deck 3",
        incident_type="Structure Fire",
        address="1402 E Roosevelt St",
        source_audio="call_42.wav",
        original_text="engine 9 structure fire",
        transcript="Engine 9 structure fire",
        parsed={},
        created_at=datetime(2026, 5, 29, 17, 43, 30, tzinfo=UTC),
    )
    request, response = await _open_stream(event_type="dispatch.incident.created")

    await sse.publish_dispatch_incident_created(incident)
    event_line, data_line = await _read_one_sse_event(response)
    await _close_stream(request)

    assert event_line == "event: dispatch.incident.created"
    body = json.loads(data_line.removeprefix("data: "))
    assert body["event_type"] == "dispatch.incident.created"
    assert body["schema_version"] == "1.0.0"
    assert body["timestamp"] == "2026-05-29T17:43:30Z"
    assert body["source"] == {"module": "emberlog-api", "instance": "api"}
    assert body["payload"]["id"] == 42
    assert body["payload"]["dispatched_at"] == "2026-05-29T10:43:25-07:00"


@pytest.mark.anyio
async def test_invalid_event_type_in_multi_filter_returns_400(async_client):
    response = await async_client.get(
        "/api/v1/sse",
        params=[
            ("event_type", "traffic.call.started"),
            ("event_type", "Invalid.Event"),
        ],
    )
    assert response.status_code == 400


@pytest.mark.anyio
async def test_a_client_too_far_behind_is_disconnected():
    import asyncio

    queue: asyncio.Queue = asyncio.Queue(maxsize=3)
    filters = sse._validate_filters(domain=None, event_type=None, system=None, site=None)
    sse.subscribers[queue] = sse._Subscriber(queue=queue, stream="events", filters=filters)
    keeps_up: asyncio.Queue = asyncio.Queue(maxsize=3)
    sse.subscribers[keeps_up] = sse._Subscriber(queue=keeps_up, stream="events", filters=filters)
    try:
        for _ in range(3):
            await sse.publish_event(_event_fixture(event_type="traffic.call.started", system="PRWC", site="J"))
            keeps_up.get_nowait()
        assert queue.qsize() == 3
        # One more than it holds: its stream is closed, the other client is unaffected.
        await sse.publish_event(_event_fixture(event_type="traffic.call.started", system="PRWC", site="J"))
        assert queue not in sse.subscribers
        assert keeps_up in sse.subscribers and keeps_up.qsize() == 1
        chunks = [chunk async for chunk in sse._event_generator(queue)]
        assert chunks == []
    finally:
        sse.subscribers.pop(queue, None)
        sse.subscribers.pop(keeps_up, None)
