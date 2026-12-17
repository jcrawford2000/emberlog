"""One-off: look up locations for incidents stored before geocoding existed.

Also retries incidents whose lookup failed because the geocoder was unreachable.
Newest first, one request at a time. Safe to stop and rerun: finished incidents
are skipped.

    python -m emberlog_api.tools.backfill_geocode --days 30
"""

import argparse
import asyncio
import logging
from collections import Counter

import httpx

from emberlog_api.app.core.settings import settings
from emberlog_api.app.db.pool import build_pool
from emberlog_api.app.services.geocoder import geocode_address

log = logging.getLogger("emberlog_api.tools.backfill_geocode")

# Give up rather than mark everything "error" while the geocoder is down.
MAX_CONSECUTIVE_ERRORS = 5
PROGRESS_EVERY = 500

# One row per address, so places dispatched to often are looked up once.
SQL_PENDING = """
SELECT btrim(address) AS address, array_agg(id) AS ids
FROM incidents
WHERE (geocode_status IS NULL OR geocode_status = 'error')
  AND btrim(address) <> ''
  AND dispatched_at >= NOW() - make_interval(days => %(days)s)
GROUP BY btrim(address)
ORDER BY max(dispatched_at) DESC
LIMIT %(limit)s
"""

SQL_UPDATE = """
UPDATE incidents
SET lat = %(lat)s, lon = %(lon)s, geocode_status = %(status)s
WHERE id = ANY(%(ids)s)
"""


async def backfill(
    pool, client: httpx.AsyncClient, *, days: int, limit: int | None, delay: float
) -> Counter[str]:
    """Returns how many incidents ended up with each status."""
    async with pool.connection() as conn:
        cursor = await conn.execute(SQL_PENDING, {"days": days, "limit": limit})
        pending = await cursor.fetchall()
    log.info("%s addresses to look up", len(pending))

    totals: Counter[str] = Counter()
    consecutive_errors = 0
    for done, (address, ids) in enumerate(pending, start=1):
        result = await geocode_address(client, address)
        if result.status == "error":
            # Left as they were, so the next run picks them up.
            totals["error"] += len(ids)
            consecutive_errors += 1
            if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                log.error("Geocoder keeps failing; stopping. Rerun to continue.")
                break
        else:
            consecutive_errors = 0
            totals[result.status] += len(ids)
            async with pool.connection() as conn:
                await conn.execute(
                    SQL_UPDATE,
                    {
                        "lat": result.lat,
                        "lon": result.lon,
                        "status": result.status,
                        "ids": ids,
                    },
                )
        if done % PROGRESS_EVERY == 0:
            log.info("%s/%s addresses, incidents so far: %s", done, len(pending), dict(totals))
        await asyncio.sleep(delay)
    return totals


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=30, help="how far back to go")
    parser.add_argument("--limit", type=int, help="at most this many addresses")
    parser.add_argument("--delay", type=float, default=0.1, help="seconds between requests")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if not settings.geocoder_url:
        parser.error("GEOCODER_URL is empty, so geocoding is turned off")

    pool = build_pool()
    await pool.open(wait=True)
    try:
        async with httpx.AsyncClient() as client:
            totals = await backfill(
                pool, client, days=args.days, limit=args.limit, delay=args.delay
            )
    finally:
        await pool.close()
    log.info("Done. Incidents: %s", dict(totals))


if __name__ == "__main__":
    asyncio.run(main())
