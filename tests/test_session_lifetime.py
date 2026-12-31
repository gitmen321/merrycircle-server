from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import Request, Response

from app.auth import dependencies, sessions
from app.controllers.cookies import attach_session
from app.repositories import base as repository_base


@pytest.fixture(autouse=True)
def isolated_context_limiter(monkeypatch):
    monkeypatch.setattr(dependencies, "rate_limit", AsyncMock())


def request(kind="web"):
    name = "mc_admin" if kind == "admin" else "mc_web"
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/admin/auth/session" if kind == "admin" else "/api/v1/auth/session",
            "headers": [
                (b"cookie", f"{name}=synthetic-test-token".encode()),
                (b"x-merrycircle-app", kind.encode()),
            ],
        }
    )


@pytest.mark.parametrize(
    "kind,idle,remaining,revoked,valid",
    [
        ("web", timedelta(days=6), timedelta(hours=1), False, True),
        ("web", timedelta(days=2), timedelta(0), False, False),
        ("web", timedelta(minutes=1), timedelta(days=6), True, False),
        ("admin", timedelta(minutes=29), timedelta(hours=1), False, True),
        ("admin", timedelta(minutes=30), timedelta(hours=1), False, False),
        ("admin", timedelta(minutes=1), timedelta(0), False, False),
    ],
)
async def test_user_absolute_lifetime_and_admin_idle_limit(
    monkeypatch, kind, idle, remaining, revoked, valid
):
    now = datetime(2026, 12, 19, tzinfo=UTC)
    user = SimpleNamespace(
        id=uuid4(),
        suspended=False,
        is_admin=kind == "admin",
        admin_mfa_secret="encrypted",
        admin_mfa_last_step=0,
        admin_mfa_version=1,
    )
    row = SimpleNamespace(
        kind=kind,
        revoked=revoked,
        expires_at=now + remaining,
        last_seen_at=now - idle,
        user_id=user.id,
        mfa_version=1,
    )
    db = SimpleNamespace(scalar=AsyncMock(return_value=row), get=AsyncMock(return_value=user))
    monkeypatch.setattr(repository_base, "clock", AsyncMock(return_value=now))
    result = await dependencies.context(request(kind), db)
    assert (result.user is user) is valid
    assert (result.session is row) is valid
    if valid:
        assert row.last_seen_at == now


@pytest.mark.parametrize(
    "kind,authenticated,seconds", [("web", True, 604800), ("admin", True, 28800), ("web", False, 1800)]
)
async def test_persistent_cookie_matches_database_expiry(monkeypatch, kind, authenticated, seconds):
    now = datetime(2026, 12, 19, tzinfo=UTC)
    monkeypatch.setattr(repository_base, "clock", AsyncMock(return_value=now))
    db = SimpleNamespace(add=Mock(), flush=AsyncMock())
    response = Response()
    user = (
        SimpleNamespace(id=uuid4(), admin_mfa_version=1, is_admin=kind == "admin") if authenticated else None
    )
    grant = await sessions.issue_session(db, kind, user)
    row = grant.row
    attach_session(response, grant)
    assert row.expires_at == now + timedelta(seconds=seconds)
    cookie = response.headers["set-cookie"]
    assert f"Max-Age={seconds}" in cookie
    assert "HttpOnly" in cookie
    assert "Path=/api/v1" in cookie


@pytest.mark.parametrize("kind,updated", [("web", False), ("admin", True)])
async def test_recent_user_activity_avoids_writes_but_admin_activity_remains_precise(
    monkeypatch, kind, updated
):
    now = datetime.now(UTC)
    last_seen = now - timedelta(seconds=10)
    user = SimpleNamespace(
        id=uuid4(),
        suspended=False,
        is_admin=kind == "admin",
        admin_mfa_secret="encrypted",
        admin_mfa_last_step=0,
        admin_mfa_version=1,
    )
    row = SimpleNamespace(
        kind=kind,
        revoked=False,
        expires_at=now + timedelta(hours=1),
        last_seen_at=last_seen,
        user_id=user.id,
        mfa_version=1,
    )
    db = SimpleNamespace(scalar=AsyncMock(return_value=row), get=AsyncMock(return_value=user))
    monkeypatch.setattr(repository_base, "clock", AsyncMock(return_value=now))
    result = await dependencies.context(request(kind), db)
    assert result.user is user
    assert row.last_seen_at == (now if updated else last_seen)
