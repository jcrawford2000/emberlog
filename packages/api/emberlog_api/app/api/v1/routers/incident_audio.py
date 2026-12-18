import logging
import re

from emberlog_api.app.core.settings import settings
from emberlog_api.app.core.write_auth import require_write_key
from emberlog_api.app.db.pool import get_pool
from emberlog_api.app.db.repositories import incident_audio
from emberlog_api.models.incident_audio import IncidentAudioOut
from emberlog_api.utils.loggersetup import configure_logging
from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from psycopg_pool import AsyncConnectionPool

configure_logging()
log = logging.getLogger("emberlog_api.v1.routers.incident_audio")

router = APIRouter(prefix="/incidents", tags=["incidents"])

# The transcriber encodes clips as Opus in an Ogg container.
ALLOWED_CONTENT_TYPES = {"audio/ogg"}

_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _error(status_code: int, code: str, message: str, **details) -> JSONResponse:
    """Error body in the API_CONTRACT shape."""
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details}},
    )


def parse_byte_range(header: str | None, size: int) -> tuple[int, int] | None | bool:
    """Parse a single-range `Range` header against a body of `size` bytes.

    Returns (start, end) inclusive for a satisfiable range, None to serve the
    whole body (no header, unparseable, or multiple ranges), or False when the
    range can't be satisfied (416).
    """
    if not header:
        return None
    m = _RANGE_RE.match(header.strip())
    if m is None:
        return None
    first, last = m.groups()
    if not first and not last:
        return None
    if not first:
        # suffix range: the last N bytes
        length = int(last)
        if length == 0:
            return False
        return max(size - length, 0), size - 1
    start = int(first)
    if start >= size:
        return False
    end = int(last) if last else size - 1
    if end < start:
        return None
    return start, min(end, size - 1)


@router.put(
    "/{incident_id}/audio",
    name="put_incident_audio",
    response_model=IncidentAudioOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_write_key)],
    responses={
        400: {"description": "Empty body"},
        401: {"description": "Missing or wrong X-API-Key"},
        404: {"description": "Incident not found"},
        413: {"description": "Clip larger than the configured limit"},
        415: {"description": "Content-Type is not audio/ogg"},
    },
)
async def put_incident_audio(
    incident_id: int,
    request: Request,
    pool: AsyncConnectionPool = Depends(get_pool),
):
    """Store the dispatch clip for an incident (raw Opus/Ogg body), replacing any earlier one.

    Also deletes clips older than the retention period.
    """
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        return _error(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "unsupported_media_type",
            "Audio must be sent as audio/ogg (Opus).",
            content_type=content_type or None,
        )

    limit = settings.incident_audio_max_bytes
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        return _error(
            status.HTTP_413_CONTENT_TOO_LARGE,
            "payload_too_large",
            "Audio clip is larger than the limit.",
            max_bytes=limit,
        )
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            return _error(
                status.HTTP_413_CONTENT_TOO_LARGE,
                "payload_too_large",
                "Audio clip is larger than the limit.",
                max_bytes=limit,
            )
    if not body:
        return _error(status.HTTP_400_BAD_REQUEST, "empty_body", "Audio clip is empty.")

    stored = await incident_audio.upsert_incident_audio(
        pool,
        incident_id=incident_id,
        content_type=content_type,
        data=bytes(body),
        retention_days=settings.incident_audio_retention_days,
    )
    if stored is None:
        return _error(
            status.HTTP_404_NOT_FOUND,
            "incident_not_found",
            f"Incident {incident_id} not found.",
        )
    log.info("Stored %s-byte audio clip for incident %s", stored.byte_size, incident_id)
    return stored


@router.get(
    "/{incident_id}/audio",
    name="get_incident_audio",
    response_class=Response,
    responses={
        200: {"content": {"audio/ogg": {}}, "description": "The whole clip"},
        206: {"content": {"audio/ogg": {}}, "description": "Part of the clip (Range request)"},
        404: {"description": "No clip for this incident, or it has expired"},
        416: {"description": "Range not satisfiable"},
    },
)
async def get_incident_audio(
    incident_id: int,
    request: Request,
    pool: AsyncConnectionPool = Depends(get_pool),
):
    """Serve an incident's clip, honoring single byte-range requests so players can seek."""
    found = await incident_audio.select_incident_audio(
        pool,
        incident_id=incident_id,
        retention_days=settings.incident_audio_retention_days,
    )
    if found is None:
        return _error(
            status.HTTP_404_NOT_FOUND,
            "audio_not_found",
            f"No audio for incident {incident_id} (missing or expired).",
        )
    content_type, data = found
    size = len(data)
    headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "public, max-age=86400",
    }

    byte_range = parse_byte_range(request.headers.get("range"), size)
    if byte_range is False:
        return Response(
            status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
            headers={**headers, "Content-Range": f"bytes */{size}"},
        )
    if byte_range is None:
        return Response(content=data, media_type=content_type, headers=headers)

    start, end = byte_range
    return Response(
        content=data[start : end + 1],
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        media_type=content_type,
        headers={**headers, "Content-Range": f"bytes {start}-{end}/{size}"},
    )
