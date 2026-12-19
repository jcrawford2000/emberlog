import logging
from datetime import datetime, timedelta
from typing import Any, Literal

from psycopg.types.json import Json

from emberlog_api.app.services.geocoder import GeocodeResult
from emberlog_api.app.services.incident_links import (
    LinkCandidate,
    address_key,
    choose_parent,
)
from emberlog_api.models.incident import IncidentIn, IncidentOut, NewIncident

SQL_INSERT = """
INSERT INTO incidents (dispatched_at, special_call, units, channel, incident_type, address, source_audio, original_text, transcript, parsed, lat, lon, geocode_status, parent_incident_id)
VALUES (%(dispatched_at)s, %(special_call)s, %(units)s, %(channel)s, %(incident_type)s, %(address)s, %(source_audio)s, %(original_text)s, %(transcript)s, %(parsed)s, %(lat)s, %(lon)s, %(geocode_status)s, %(parent_incident_id)s)
RETURNING id, created_at
"""

SQL_OUTBOX_INSERT = """
INSERT INTO incident_outbox (incident_id, event_type, created_at, payload)
VALUES (%(incident_id)s, %(event_type)s, %(created_at)s, %(payload)s)
RETURNING id
"""

# Columns read into IncidentOut, in the order _row_to_incident expects.
# linked_incident_ids is derived: the dispatches that link to this one.
INCIDENT_COLUMNS = """id, dispatched_at, special_call, units, channel, incident_type, address,
       source_audio, original_text, transcript, parsed, created_at, lat, lon,
       geocode_status, inferred_address, parent_incident_id,
       ARRAY(
           SELECT linked.id
           FROM incidents AS linked
           WHERE linked.parent_incident_id = incidents.id
           ORDER BY linked.dispatched_at, linked.id
       ) AS linked_incident_ids"""

# Earlier incidents a new dispatch may link to, newest first.
SQL_SELECT_LINK_CANDIDATES = """
SELECT id, dispatched_at, address, channel, parent_incident_id
FROM incidents
WHERE dispatched_at >= %(dispatched_at)s - %(window)s
  AND dispatched_at <= %(dispatched_at)s
  AND address IS NOT NULL
ORDER BY dispatched_at DESC, id DESC
"""

# Two dispatches to one address stored at once must not both start an incident.
SQL_LOCK_ADDRESS = "SELECT pg_advisory_xact_lock(hashtext(%(key)s))"

SQL_SELECT_INCIDENT = f"""
SELECT {INCIDENT_COLUMNS}
FROM incidents
WHERE id=%(id)s
"""

# Never replaces a location the geocoder found.
SQL_SET_INFERRED_LOCATION = f"""
UPDATE incidents
SET lat = %(lat)s, lon = %(lon)s, geocode_status = 'inferred',
    inferred_address = %(address)s
WHERE id = %(id)s AND geocode_status IS DISTINCT FROM 'ok'
RETURNING {INCIDENT_COLUMNS}
"""

SQL_INCIDENT_EXISTS = "SELECT 1 FROM incidents WHERE id = %(id)s"

log = logging.getLogger("emberlog_api.v1.db.repositories.incidents")


class IncidentNotFound(ValueError):
    """No incident with that id."""


async def insert_incident(
    pool,
    payload: IncidentIn,
    geocoded: GeocodeResult | None = None,
    *,
    link_window: timedelta = timedelta(hours=2),
) -> dict[str, Any]:
    """Store a dispatch, linked to the incident it adds to, and queue it in the outbox.

    Returns id, created_at and parent_incident_id (None when unlinked).
    """
    log.debug("Inserting new incident")
    params = {
        "dispatched_at": payload.dispatched_at,
        "special_call": payload.special_call,
        "units": payload.units,
        "channel": payload.channel,
        "incident_type": payload.incident_type,
        "address": payload.address,
        "source_audio": payload.source_audio,
        "original_text": payload.original_text,
        "transcript": payload.transcript,
        "parsed": Json(payload.parsed),
        "lat": geocoded.lat if geocoded else None,
        "lon": geocoded.lon if geocoded else None,
        "geocode_status": geocoded.status if geocoded else None,
        "parent_incident_id": None,
    }
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            params["parent_incident_id"] = await _find_parent(
                cur, payload, link_window
            )
            await cur.execute(SQL_INSERT, params)
            row = await cur.fetchone()
            inc_id = row[0]
            created_at = row[1]
            log.info(
                "Incident %s inserted at %s (parent %s)",
                inc_id,
                created_at,
                params["parent_incident_id"],
            )
            outbox_params = {
                "incident_id": inc_id,
                "created_at": created_at,
                "payload": payload.model_dump_json(),
                "event_type": "incident.created",
            }
            log.info("Adding to notifier outbox")
            await cur.execute(SQL_OUTBOX_INSERT, outbox_params)
            row = await cur.fetchone()
            log.info("Notifier Outbox record created. ID:%s", row[0])
            return {
                "id": inc_id,
                "created_at": created_at,
                "parent_incident_id": params["parent_incident_id"],
            }


async def _find_parent(cur, payload: IncidentIn, window: timedelta) -> int | None:
    """The incident this dispatch adds to, if any (see services.incident_links)."""
    key = address_key(payload.address)
    if not key:
        return None
    await cur.execute(SQL_LOCK_ADDRESS, {"key": key})
    await cur.execute(
        SQL_SELECT_LINK_CANDIDATES,
        {"dispatched_at": payload.dispatched_at, "window": window},
    )
    candidates = [LinkCandidate(*row) for row in await cur.fetchall()]
    return choose_parent(candidates, address=payload.address, channel=payload.channel)


async def select_incident(pool, incident_id: int) -> IncidentOut:
    params = {
        "id": incident_id,
    }
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(SQL_SELECT_INCIDENT, params)
            row = await cur.fetchone()
            if row is None:
                raise IncidentNotFound(f"Incident {incident_id} not found")
            return _row_to_incident(row)


def _row_to_incident(row) -> IncidentOut:
    return IncidentOut(
        id=row[0],
        dispatched_at=row[1],
        special_call=row[2],
        units=row[3],
        channel=row[4],
        incident_type=row[5],
        address=row[6],
        source_audio=row[7],
        original_text=row[8],
        transcript=row[9],
        parsed=row[10],
        created_at=row[11],
        lat=row[12],
        lon=row[13],
        geocode_status=row[14],
        inferred_address=row[15],
        parent_incident_id=row[16],
        linked_incident_ids=list(row[17] or []),
    )


SetLocationOutcome = Literal["updated", "not_found", "geocoded"]


async def set_inferred_location(
    pool, *, incident_id: int, address: str, lat: float, lon: float
) -> tuple[SetLocationOutcome, IncidentOut | None]:
    """Store an inferred location, unless the geocoder already placed the incident.

    Returns ("updated", incident), ("not_found", None) or ("geocoded", None).
    """
    params = {"id": incident_id, "address": address, "lat": lat, "lon": lon}
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(SQL_SET_INFERRED_LOCATION, params)
            row = await cur.fetchone()
            if row is not None:
                return "updated", _row_to_incident(row)
            await cur.execute(SQL_INCIDENT_EXISTS, params)
            if await cur.fetchone() is None:
                return "not_found", None
            return "geocoded", None


async def list_incidents(
    pool,
    *,
    from_dispatched_at: datetime | None,
    to_dispatched_at: datetime | None,
    incident_type: str | None,
    channel: str | None,
    units: list[str] | None,
    address_search: str | None,
    limit: int,
    offset: int,
) -> tuple[list[IncidentOut], int]:
    filters: list[str] = []
    params: dict[str, Any] = {"limit": limit, "offset": offset}

    if from_dispatched_at:
        filters.append("dispatched_at >= %(from_dispatched_at)s")
        params["from_dispatched_at"] = from_dispatched_at

    if to_dispatched_at:
        filters.append("dispatched_at <= %(to_dispatched_at)s")
        params["to_dispatched_at"] = to_dispatched_at

    if incident_type:
        filters.append("incident_type = %(incident_type)s")
        params["incident_type"] = incident_type

    if channel:
        filters.append("channel = %(channel)s")
        params["channel"] = channel

    if units:
        filters.append("units && %(units)s")
        params["units"] = units

    if address_search:
        filters.append("address ILIKE %(address_search)s")
        params["address_search"] = f"%{address_search}%"

    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""

    sql_select = f"""
    SELECT {INCIDENT_COLUMNS}
    FROM incidents{where_clause}
    ORDER BY dispatched_at DESC
    LIMIT %(limit)s OFFSET %(offset)s
    """

    sql_count = f"""
    SELECT COUNT(*)
    FROM incidents{where_clause}
    """

    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            log.debug("Counting incidents with filters: %s", filters)
            await cur.execute(sql_count, params)
            count_row = await cur.fetchone()
            total = count_row[0] if count_row else 0

            log.debug("Selecting incidents with filters: %s", filters)
            await cur.execute(sql_select, params)
            rows = await cur.fetchall()
            items = [_row_to_incident(row) for row in rows]

    return items, total
