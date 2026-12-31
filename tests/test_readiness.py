from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import httpx
import pytest

from app.main import app
from app.repositories import health as health_storage
from app.services import health


@pytest.mark.parametrize("revision,expected", [("0006", 200), ("0005", 503), ("0004", 503), ("0003", 503), ("0002", 503), ("0001", 503), (None, 503), ("unknown", 503)])
async def test_readiness_checks_committed_migration_head(monkeypatch, revision, expected):
    db = AsyncMock()
    db.scalar.return_value = revision

    @asynccontextmanager
    async def session():
        yield db

    monkeypatch.setattr(health_storage, "session_factory", lambda: session)
    assert health.required_schema_revision() == "0006"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health/ready")
        assert response.status_code == expected
        assert response.json()["status"] == ("ready" if expected == 200 else "not_ready")


async def test_readiness_returns_503_when_database_is_unavailable(monkeypatch):
    @asynccontextmanager
    async def unavailable():
        raise ConnectionError("synthetic database failure")
        yield  # pragma: no cover

    monkeypatch.setattr(health_storage, "session_factory", lambda: unavailable)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health/ready")
        assert response.status_code == 503
        assert "synthetic database failure" not in response.text
