import logging
from typing import Any

from emberlog_api.models.incident_audio import IncidentAudioOut

log = logging.getLogger("emberlog_api.v1.db.repositories.incident_audio")

# Inserting through a SELECT on incidents yields no row (instead of a foreign-key
# error) when the incident doesn't exist. Re-uploading replaces the clip.
SQL_UPSERT_AUDIO = """
INSERT INTO incident_audio (incident_id, content_type, byte_size, data)
SELECT id, %(content_type)s, %(byte_size)s, %(data)s
FROM incidents
WHERE id = %(incident_id)s
ON CONFLICT (incident_id) DO UPDATE
SET content_type = EXCLUDED.content_type,
    byte_size = EXCLUDED.byte_size,
    data = EXCLUDED.data,
    created_at = NOW()
RETURNING incident_id, content_type, byte_size, created_at
"""

SQL_DELETE_EXPIRED_AUDIO = """
DELETE FROM incident_audio
WHERE created_at < NOW() - make_interval(days => %(retention_days)s)
"""

SQL_SELECT_AUDIO = """
SELECT content_type, data
FROM incident_audio
WHERE incident_id = %(incident_id)s
  AND created_at >= NOW() - make_interval(days => %(retention_days)s)
"""


async def upsert_incident_audio(
    pool,
    *,
    incident_id: int,
    content_type: str,
    data: bytes,
    retention_days: int,
) -> IncidentAudioOut | None:
    """Store (or replace) an incident's clip and delete clips past retention.

    Both happen in one transaction. Returns None when the incident doesn't exist.
    """
    params: dict[str, Any] = {
        "incident_id": incident_id,
        "content_type": content_type,
        "byte_size": len(data),
        "data": data,
    }
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(SQL_UPSERT_AUDIO, params)
            row = await cur.fetchone()
            if row is None:
                return None
            await cur.execute(
                SQL_DELETE_EXPIRED_AUDIO, {"retention_days": retention_days}
            )
            if cur.rowcount:
                log.info("Deleted %s audio clips past retention", cur.rowcount)
            return IncidentAudioOut(
                incident_id=row[0],
                content_type=row[1],
                byte_size=row[2],
                created_at=row[3],
            )


async def select_incident_audio(
    pool, *, incident_id: int, retention_days: int
) -> tuple[str, bytes] | None:
    """Return (content_type, data) for an incident's clip, or None if missing or expired."""
    params = {"incident_id": incident_id, "retention_days": retention_days}
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(SQL_SELECT_AUDIO, params)
            row = await cur.fetchone()
            if row is None:
                return None
            return row[0], bytes(row[1])
