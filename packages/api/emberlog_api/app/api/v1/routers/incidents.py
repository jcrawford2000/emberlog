import logging
from datetime import datetime, timedelta

from emberlog_api.app.api.v1.routers.sse import (
    publish_dispatch_incident_created,
    publish_dispatch_incident_updated,
)
from emberlog_api.app.core.settings import settings
from emberlog_api.app.core.write_auth import require_write_key
from emberlog_api.app.db.pool import get_pool
from emberlog_api.app.db.repositories import incidents
from emberlog_api.app.services.geocoder import geocode_incident, get_geocoder_client
from emberlog_api.models.incident import (
    IncidentIn,
    IncidentListOut,
    IncidentLocationIn,
    IncidentOut,
    Links,
    LinkTarget,
    NewIncident,
)
from emberlog_api.utils.loggersetup import configure_logging
import httpx
from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import JSONResponse
from psycopg_pool import AsyncConnectionPool

configure_logging()
log = logging.getLogger("emberlog_api.v1.routers.incidents")

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.get("", name="list_incidents", response_model=IncidentListOut)
@router.get("/", include_in_schema=False)
async def list_incidents(
    *,
    from_dispatched_at: datetime | None = Query(None),
    to_dispatched_at: datetime | None = Query(None),
    incident_type: str | None = Query(None),
    channel: str | None = Query(None),
    units: list[str] | None = Query(None),
    address_search: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    pool: AsyncConnectionPool = Depends(get_pool),
):
    limit = page_size
    offset = (page - 1) * page_size
    items, total = await incidents.list_incidents(
        pool=pool,
        from_dispatched_at=from_dispatched_at,
        to_dispatched_at=to_dispatched_at,
        incident_type=incident_type,
        channel=channel,
        units=units,
        address_search=address_search,
        limit=limit,
        offset=offset,
    )

    return IncidentListOut(items=items, total=total, page=page, page_size=page_size)


@router.get(
    "/{incident_id}",
    name="get_incident",
    response_model=IncidentOut,
    responses={404: {"description": "Incident not found"}},
)
async def get_incident(incident_id: int, pool: AsyncConnectionPool = Depends(get_pool)):
    try:
        return await incidents.select_incident(pool=pool, incident_id=incident_id)
    except incidents.IncidentNotFound:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={
                "error": {
                    "code": "incident_not_found",
                    "message": f"Incident {incident_id} not found.",
                    "details": {},
                }
            },
        )


def _error(status_code: int, code: str, message: str, **details) -> JSONResponse:
    """Error body in the API_CONTRACT shape."""
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details}},
    )


@router.put(
    "/{incident_id}/location",
    name="put_incident_location",
    response_model=IncidentOut,
    dependencies=[Depends(require_write_key)],
    responses={
        401: {"description": "Missing or wrong X-API-Key"},
        404: {"description": "Incident not found"},
        409: {"description": "The geocoder already placed this incident"},
        422: {"description": "Invalid body, or coordinates outside the region"},
    },
)
async def put_incident_location(
    incident_id: int,
    payload: IncidentLocationIn,
    pool: AsyncConnectionPool = Depends(get_pool),
):
    """Store a location inferred for an incident the geocoder couldn't place (used by the locator).

    Sets geocode_status to "inferred"; `address` keeps what was heard. Repeating
    the call is safe. Never replaces a location the geocoder found.
    """
    min_lat, min_lon, max_lat, max_lon = settings.location_bounds
    if not (min_lat <= payload.lat <= max_lat and min_lon <= payload.lon <= max_lon):
        return _error(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "location_out_of_region",
            "Coordinates are outside the region.",
            bounds=[min_lat, min_lon, max_lat, max_lon],
        )
    outcome, incident = await incidents.set_inferred_location(
        pool,
        incident_id=incident_id,
        address=payload.address,
        lat=payload.lat,
        lon=payload.lon,
    )
    if outcome == "not_found":
        return _error(
            status.HTTP_404_NOT_FOUND,
            "incident_not_found",
            f"Incident {incident_id} not found.",
        )
    if outcome == "geocoded" or incident is None:
        return _error(
            status.HTTP_409_CONFLICT,
            "already_geocoded",
            f"Incident {incident_id} already has a geocoded location.",
        )
    log.info(
        "Inferred location for incident %s: %s (%.5f, %.5f)",
        incident_id,
        payload.address,
        payload.lat,
        payload.lon,
    )
    await publish_dispatch_incident_updated(incident)
    return incident


@router.post(
    "/",
    response_model=NewIncident,
    status_code=status.HTTP_201_CREATED,
    name="create_incident",
    dependencies=[Depends(require_write_key)],
    responses={401: {"description": "Missing or wrong X-API-Key"}},
)
async def create_incident(
    request: Request,
    payload: IncidentIn,
    pool: AsyncConnectionPool = Depends(get_pool),
    geocoder_client: httpx.AsyncClient = Depends(get_geocoder_client),
):
    # Before storing, so the created event already carries the location.
    geocoded = await geocode_incident(geocoder_client, payload.address)
    resp = await incidents.insert_incident(
        pool=pool,
        payload=payload,
        geocoded=geocoded,
        link_window=timedelta(minutes=settings.incident_link_window_minutes),
    )
    resp_id = resp["id"]
    resp_created_at = resp["created_at"]
    parent_id = resp.get("parent_incident_id")
    location = request.url_for("get_incident", incident_id=resp_id)
    log.debug(f"Inserted incident with id {resp_id}: {location}")
    links = Links(self=LinkTarget(_url=str(location)))
    new_incident = NewIncident(id=resp_id, created_at=resp_created_at, links=links)
    incident = IncidentOut(
        id=new_incident.id,
        dispatched_at=payload.dispatched_at,
        special_call=payload.special_call,
        units=payload.units,
        channel=payload.channel,
        incident_type=payload.incident_type,
        address=payload.address,
        source_audio=payload.source_audio,
        original_text=payload.original_text,
        transcript=payload.transcript,
        parsed=payload.parsed,
        created_at=new_incident.created_at,
        lat=geocoded.lat if geocoded else None,
        lon=geocoded.lon if geocoded else None,
        geocode_status=geocoded.status if geocoded else None,
        parent_incident_id=parent_id,
    )
    await publish_dispatch_incident_created(incident)
    if parent_id is not None:
        # The parent's linked_incident_ids now includes this dispatch.
        try:
            parent = await incidents.select_incident(pool=pool, incident_id=parent_id)
        except incidents.IncidentNotFound:
            log.warning("Parent incident %s of %s is gone", parent_id, resp_id)
        else:
            await publish_dispatch_incident_updated(parent)

    log.debug("Published to SSE")
    return NewIncident(id=resp_id, created_at=resp_created_at, links=links)
