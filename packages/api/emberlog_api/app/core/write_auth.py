"""Only modules holding the write key may change data; reads stay open.

Writers (the transcriber, the locator) send `X-API-Key: <API_WRITE_KEY>`. With no key
configured the API refuses every write rather than accepting them from anyone.
"""

import hmac
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from emberlog_api.app.core.settings import settings

log = logging.getLogger("emberlog_api.app.core.write_auth")

HEADER = "X-API-Key"


class WriteNotAllowed(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


async def require_write_key(request: Request) -> None:
    """Dependency for every route that changes data."""
    expected = settings.api_write_key
    if not expected:
        log.error("Write refused: API_WRITE_KEY is not configured")
        raise WriteNotAllowed(503, "writes_disabled", "Writes are disabled: no write key is configured.")
    given = request.headers.get(HEADER, "")
    if not hmac.compare_digest(given.encode(), expected.encode()):
        client = request.client.host if request.client else "unknown"
        log.warning("Write refused from %s: %s", client, "wrong key" if given else "no key")
        raise WriteNotAllowed(401, "unauthorized", f"A valid {HEADER} header is required to write.")


async def _handle(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, WriteNotAllowed)
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message, "details": {}}},
    )


def install(app: FastAPI) -> None:
    """Return refusals in the API_CONTRACT error shape."""
    app.add_exception_handler(WriteNotAllowed, _handle)
    if not settings.api_write_key:
        log.warning("API_WRITE_KEY is not set: every write will be refused")
