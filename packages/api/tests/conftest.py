import httpx
import pytest

from emberlog_api.app.core.settings import settings

TEST_WRITE_KEY = "test-write-key"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def write_key(monkeypatch):
    """Writers hold the key by default; tests of refusals clear or change it."""
    monkeypatch.setattr(settings, "api_write_key", TEST_WRITE_KEY)
    return TEST_WRITE_KEY


@pytest.fixture
async def async_client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        follow_redirects=True,
        headers={"X-API-Key": TEST_WRITE_KEY},
    ) as client:
        yield client
