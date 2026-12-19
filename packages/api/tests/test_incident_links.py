"""Linking a dispatch to the incident it adds to (roadmap Phase 5, D4)."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI

from emberlog_api.app.api.v1.routers import incidents
from emberlog_api.app.api.v1.routers.sse import build_dispatch_incident_created_event
from emberlog_api.app.db.pool import get_pool
from emberlog_api.app.db.repositories import incidents as incidents_repo
from emberlog_api.app.services.geocoder import get_geocoder_client
from emberlog_api.app.services.incident_links import (
    LinkCandidate,
    address_key,
    choose_parent,
)
from emberlog_api.models.incident import IncidentIn, IncidentOut

T0 = datetime(2026, 12, 18, 10, 0)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("1110 North Dysart Road", "1110 N Dysart Rd"),
        ("1110 N. Dysart Rd.", "1110 n dysart rd"),
        ("27th Ave and Indian School", "Indian School & 27th Avenue"),
        ("27th Ave at Indian School Rd", "indian school rd and 27th ave"),
    ],
)
def test_spellings_of_one_place_share_a_key(a, b):
    assert address_key(a) == address_key(b)


def test_different_places_have_different_keys():
    assert address_key("1110 N Dysart Rd") != address_key("1112 N Dysart Rd")
    assert address_key("100 E Main St") != address_key("100 W Main St")


@pytest.mark.parametrize("address", [None, "", "  ", "..."])
def test_no_address_no_key(address):
    assert address_key(address) == ""


def candidate(id, minutes_before, address="1110 N Dysart Rd", channel="K-Deck 2", parent=None):
    return LinkCandidate(
        id=id,
        dispatched_at=T0 - timedelta(minutes=minutes_before),
        address=address,
        channel=channel,
        parent_incident_id=parent,
    )


def test_links_to_the_incident_at_the_same_address():
    found = [candidate(1, 20, address="99 W Elm St"), candidate(2, 30)]
    assert choose_parent(found, address="1110 North Dysart Road", channel="K-Deck 7") == 2


def test_links_to_the_first_dispatch_not_a_linked_one():
    found = [candidate(3, 5, parent=1), candidate(1, 40)]
    assert choose_parent(found, address="1110 N Dysart Rd", channel="K-Deck 2") == 1


def test_the_most_recent_match_wins():
    # Two separate incidents at one address (e.g. matched before this rule existed).
    found = [candidate(8, 10), candidate(4, 90)]
    assert choose_parent(found, address="1110 N Dysart Rd", channel="K-Deck 9") == 8


def test_channel_breaks_a_tie():
    found = [candidate(5, 10, channel="K-Deck 3"), candidate(6, 10, channel="K-Deck 7")]
    assert choose_parent(found, address="1110 N Dysart Rd", channel="K-Deck 3") == 5
    assert choose_parent(found, address="1110 N Dysart Rd", channel="K-Deck 7") == 6


@pytest.mark.parametrize("address", [None, "", "99 W Elm St"])
def test_unlinked_when_nothing_matches(address):
    assert choose_parent([candidate(1, 10)], address=address, channel="K-Deck 2") is None


class FakeCursor:
    """Answers the candidate query with `rows`, and the insert with id 50."""

    def __init__(self, rows):
        self.rows = rows
        self.executed: list[tuple[str, dict]] = []
        self.last = None

    async def execute(self, sql, params=None):
        self.executed.append((sql, params))
        self.last = sql

    async def fetchall(self):
        return self.rows

    async def fetchone(self):
        if "RETURNING id, created_at" in self.last:
            return (50, datetime(2026, 12, 18, 17, 0, tzinfo=UTC))
        return (1,)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakePool:
    def __init__(self, cursor):
        self._cursor = cursor

    def connection(self):
        pool = self

        class Conn:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            def cursor(self):
                return pool._cursor

        return Conn()


def new_dispatch(**overrides) -> IncidentIn:
    base = dict(
        dispatched_at=T0,
        special_call=True,
        units=["Rescue 7"],
        channel="K-Deck 8",
        incident_type="Fall Injury",
        address="1110 North Dysart Road",
        source_audio="call.wav",
        transcript="Special call Rescue 7 ...",
    )
    base.update(overrides)
    return IncidentIn(**base)


@pytest.mark.anyio
async def test_insert_stores_the_parent_found_in_the_window():
    cur = FakeCursor([(3, T0 - timedelta(minutes=5), "1110 N Dysart Rd", "K-Deck 2", 1)])
    resp = await incidents_repo.insert_incident(
        FakePool(cur), new_dispatch(), link_window=timedelta(minutes=90)
    )
    assert resp["parent_incident_id"] == 1
    candidates_params = next(p for sql, p in cur.executed if "pg_advisory" not in sql)
    assert candidates_params == {"dispatched_at": T0, "window": timedelta(minutes=90)}
    insert_params = next(p for sql, p in cur.executed if "INSERT INTO incidents" in sql)
    assert insert_params["parent_incident_id"] == 1


@pytest.mark.anyio
async def test_insert_without_an_address_skips_matching():
    cur = FakeCursor([])
    resp = await incidents_repo.insert_incident(FakePool(cur), new_dispatch(address=None))
    assert resp["parent_incident_id"] is None
    assert not any("pg_advisory" in sql or "dispatched_at >=" in sql for sql, _ in cur.executed)


def stored(id, **overrides) -> IncidentOut:
    base = dict(
        id=id,
        dispatched_at=T0,
        units=["Engine 28"],
        channel="K-Deck 2",
        incident_type="Fall Injury",
        address="1110 N Dysart Rd",
        source_audio="call.wav",
        transcript="...",
        created_at=datetime(2026, 12, 18, 17, 0, tzinfo=UTC),
    )
    base.update(overrides)
    return IncidentOut(**base)


async def post_dispatch(monkeypatch, parent_id):
    created, updated, looked_up = [], [], []

    async def fake_insert(pool, payload, geocoded, **_):
        return {
            "id": 50,
            "created_at": datetime(2026, 12, 18, 17, 0, tzinfo=UTC),
            "parent_incident_id": parent_id,
        }

    async def fake_select(pool, incident_id):
        looked_up.append(incident_id)
        return stored(incident_id, linked_incident_ids=[50])

    async def fake_geocode(client, address):
        return None

    async def capture_created(incident):
        created.append(incident)

    async def capture_updated(incident):
        updated.append(incident)

    monkeypatch.setattr(incidents_repo, "insert_incident", fake_insert)
    monkeypatch.setattr(incidents_repo, "select_incident", fake_select)
    monkeypatch.setattr(incidents, "geocode_incident", fake_geocode)
    monkeypatch.setattr(incidents, "publish_dispatch_incident_created", capture_created)
    monkeypatch.setattr(incidents, "publish_dispatch_incident_updated", capture_updated)

    app = FastAPI()
    app.include_router(incidents.router, prefix="/api/v1")
    app.dependency_overrides[get_pool] = lambda: None
    app.dependency_overrides[get_geocoder_client] = lambda: None
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        headers={"X-API-Key": "test-write-key"},
    ) as api:
        response = await api.post(
            "/api/v1/incidents/",
            json=new_dispatch().model_dump(mode="json"),
        )
    assert response.status_code == 201
    return created, updated, looked_up


@pytest.mark.anyio
async def test_a_linked_dispatch_also_updates_its_parent(monkeypatch):
    created, updated, looked_up = await post_dispatch(monkeypatch, parent_id=1)
    assert [i.parent_incident_id for i in created] == [1]
    assert looked_up == [1]
    assert [(i.id, i.linked_incident_ids) for i in updated] == [(1, [50])]


@pytest.mark.anyio
async def test_an_unlinked_dispatch_sends_no_update(monkeypatch):
    created, updated, looked_up = await post_dispatch(monkeypatch, parent_id=None)
    assert [i.parent_incident_id for i in created] == [None]
    assert updated == looked_up == []


def test_payload_carries_both_link_fields():
    payload = build_dispatch_incident_created_event(stored(50))["payload"]
    assert payload["parent_incident_id"] is None
    assert payload["linked_incident_ids"] == []


def test_row_maps_link_columns():
    row = (
        7, T0, True, ["Rescue 7"], "K-Deck 8", "Fall Injury", "1110 N Dysart Rd",
        "call.wav", None, "...", {}, datetime(2026, 12, 18, 17, 0, tzinfo=UTC),
        None, None, None, None, 1, [9, 12],
    )
    incident = incidents_repo._row_to_incident(row)
    assert incident.parent_incident_id == 1
    assert incident.linked_incident_ids == [9, 12]
