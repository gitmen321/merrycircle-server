import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import Request, Response
from pydantic import ValidationError

from app.auth import dependencies, passwords
from app.auth.dependencies import Context
from app.controllers.auth import AuthController
from app.core.client_identity import client_identity
from app.core.config import Settings, settings
from app.core.error_handlers import domain_error
from app.core.errors import DomainError
from app.main import app
from app.policies import rate_limits as rate_policies
from app.repositories import base as repository_base
from app.repositories import rate_limits as rate_storage
from app.schemas.api import Login, ProfileUpdate, Registration
from app.services import auth


def request(peer="192.0.2.1", forwarded=None, method="GET"):
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded is not None else []
    return Request(
        {
            "type": "http",
            "method": method,
            "path": "/api/v1/auth/session",
            "headers": headers,
            "client": (peer, 1234),
        }
    )


@pytest.mark.parametrize(
    "peer,forwarded,networks,expected",
    [
        ("192.0.2.1", "203.0.113.9", [], "192.0.2.1"),
        ("192.0.2.1", "203.0.113.9", ["10.0.0.0/24"], "192.0.2.1"),
        ("10.0.0.2", "198.51.100.1, 203.0.113.9", ["10.0.0.0/24"], "203.0.113.9"),
        ("10.0.0.2", "198.51.100.1, 10.0.0.3", ["10.0.0.0/24"], "198.51.100.1"),
        ("10.0.0.2", "malformed, 203.0.113.9", ["10.0.0.0/24"], "10.0.0.2"),
        ("10.0.0.2", None, ["10.0.0.0/24"], "10.0.0.2"),
        ("10.0.0.2", "10.0.0.3", ["10.0.0.0/24"], "10.0.0.2"),
        ("2001:db8::1", "203.0.113.9", [], "2001:db8::1"),
        ("testclient", "203.0.113.9", [], "unknown"),
    ],
)
def test_forwarded_identity_requires_a_verified_peer(monkeypatch, peer, forwarded, networks, expected):
    monkeypatch.setattr(settings(), "trusted_proxy_cidrs", networks)
    assert client_identity(request(peer, forwarded)) == expected


@pytest.mark.parametrize("network", ["0.0.0.0/0", "::/0", "not-a-network"])
def test_config_rejects_unsafe_proxy_networks(network):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, trusted_proxy_cidrs=[network])


async def test_reusing_a_session_does_not_consume_issuance_budget(monkeypatch):
    row = SimpleNamespace(csrf_token="csrf", pending_invitation_id=None)
    limiter, create = AsyncMock(), AsyncMock()
    monkeypatch.setattr(rate_policies, "rate_limit", limiter)
    monkeypatch.setattr(auth, "issue_session", create)
    result = await AuthController(None, Context(None, row, "web")).current_session(request(), Response())
    assert result.csrf_token == "csrf"
    limiter.assert_not_awaited()
    create.assert_not_awaited()


async def test_session_issuance_is_limited_before_insert(monkeypatch):
    denied = DomainError("RATE_LIMITED", "Try later.", 429, {"retry_after_seconds": 12})
    limiter, create = AsyncMock(side_effect=denied), AsyncMock()
    monkeypatch.setattr(rate_policies, "rate_limit", limiter)
    monkeypatch.setattr(auth, "issue_session", create)
    with pytest.raises(DomainError):
        await AuthController(None, Context(None, None, "web")).current_session(request(), Response())
    create.assert_not_awaited()
    limiter.assert_awaited_once_with("session-issuance:192.0.2.1", 30, 60)


@pytest.mark.parametrize("blocked_on", [1, 2])
async def test_login_throttles_before_account_lookup_or_password_work(monkeypatch, blocked_on):
    limiter = AsyncMock(
        side_effect=[None] * (blocked_on - 1) + [DomainError("RATE_LIMITED", "Try later", 429)]
    )
    lookup, verify = AsyncMock(), AsyncMock()
    monkeypatch.setattr(rate_policies, "rate_limit", limiter)
    monkeypatch.setattr(auth, "password_valid", verify)
    service = AuthController(SimpleNamespace(scalar=lookup), Context(None, None, "web"))
    with pytest.raises(DomainError) as error:
        await service.login(Login(email="person@example.com", password="incorrect"), request(), Response())
    assert error.value.status == 429
    lookup.assert_not_awaited()
    verify.assert_not_awaited()


async def test_unknown_accounts_reuse_dummy_hash_and_generic_error(monkeypatch):
    verify, hash_new = AsyncMock(return_value=False), AsyncMock()
    monkeypatch.setattr(rate_policies, "rate_limit", AsyncMock())
    monkeypatch.setattr(auth, "password_valid", verify)
    monkeypatch.setattr(auth, "password_hash", hash_new)
    service = AuthController(SimpleNamespace(scalar=AsyncMock(return_value=None)), Context(None, None, "web"))
    for email in ["unknown-one@example.com", "unknown-two@example.com"]:
        with pytest.raises(DomainError) as error:
            await service.login(Login(email=email, password="wrong"), request(), Response())
        assert error.value.code == "SIGN_IN_FAILED"
    assert all(call.args == (passwords.DUMMY_PASSWORD_HASH, "wrong") for call in verify.await_args_list)
    hash_new.assert_not_awaited()


async def test_retry_information_is_safe_and_machine_readable():
    response = await domain_error(
        request(), DomainError("RATE_LIMITED", "Try later", 429, {"retry_after_seconds": 12})
    )
    assert response.status_code == 429
    assert response.headers["retry-after"] == "12"
    assert response.headers["cache-control"] == "no-store"


async def test_password_work_has_bounded_wait(monkeypatch):
    monkeypatch.setattr(passwords, "hash_slots", asyncio.Semaphore(0))
    with pytest.raises(DomainError) as error:
        await passwords.password_hash("a-synthetic-test-password")
    assert error.value.status == 503
    assert error.value.code == "AUTH_BUSY"


async def test_cancelling_http_work_does_not_release_running_hash_slot(monkeypatch):
    import threading

    entered, release = threading.Event(), threading.Event()
    slots = asyncio.Semaphore(1)
    monkeypatch.setattr(passwords, "hash_slots", slots)

    def work():
        entered.set()
        release.wait(timeout=5)

    task = asyncio.create_task(passwords._password_work(work))
    try:
        for _ in range(100):
            if entered.is_set():
                break
            await asyncio.sleep(0.01)
        assert entered.is_set()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert slots.locked()
    finally:
        release.set()
        await asyncio.wait_for(slots.acquire(), timeout=2)
        slots.release()


async def test_suspended_account_cannot_reach_personalized_read(monkeypatch):
    now = datetime.now(UTC)
    user = SimpleNamespace(id=uuid4(), suspended=True)
    session = SimpleNamespace(kind="web", revoked=False, expires_at=now + timedelta(days=1), user_id=user.id)
    db = SimpleNamespace(scalar=AsyncMock(return_value=session), get=AsyncMock(return_value=user))
    monkeypatch.setattr(repository_base, "clock", AsyncMock(return_value=now))
    req = request()
    req.scope["headers"] = [(b"cookie", b"mc_web=synthetic-cookie")]
    with pytest.raises(DomainError) as error:
        await dependencies.context(req, db)
    assert error.value.status == 403


@pytest.mark.parametrize(
    "model,payload",
    [
        (
            Registration,
            {
                "email": "person@example.com",
                "password": "a-long-test-password",
                "display_name": "Person",
                "adult_attested": True,
                "is_admin": True,
            },
        ),
        (ProfileUpdate, {"display_name": "Person", "suspended": False}),
    ],
)
def test_input_cannot_mass_assign_privileges(model, payload):
    with pytest.raises(ValidationError):
        model.model_validate(payload)


@pytest.mark.parametrize("streaming", [False, True])
async def test_large_body_is_rejected_before_database_or_route(streaming):
    async def body():
        yield b"x" * 32768
        yield b"x" * 32769

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/auth/register", content=body() if streaming else b"x" * 65537)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-frame-options"] == "DENY"


async def test_long_query_is_rejected_without_database():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/events", params={"city": "x" * 4097})
    assert response.status_code == 414


@pytest.mark.parametrize("length", ["-1", "invalid"])
async def test_invalid_content_length_is_rejected(length):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/auth/register", content=b"{}", headers={"Content-Length": length}
        )
    assert response.status_code == 400


async def test_request_body_is_replayed_unchanged_for_valid_json():
    from fastapi import FastAPI

    from app.middleware.request_limits import RequestLimits

    sample = FastAPI()
    sample.add_middleware(RequestLimits)

    @sample.post("/echo")
    async def echo(payload: dict):
        return payload

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=sample), base_url="http://test") as client:
        response = await client.post("/echo", json={"title": "A circle", "interests": ["Books"]})
    assert response.status_code == 200
    assert response.json() == {"title": "A circle", "interests": ["Books"]}


async def test_body_timeout_does_not_execute_route():
    from app.middleware.request_limits import RequestLimits

    route, send = AsyncMock(), AsyncMock()
    receive = AsyncMock(side_effect=TimeoutError)
    await RequestLimits(route)(request().scope, receive, send)
    route.assert_not_awaited()
    assert send.await_args_list[0].args[0]["status"] == 408


def test_all_business_routes_depend_on_session_and_csrf_context():
    from fastapi.routing import APIRoute

    for route in app.routes:
        if isinstance(route, APIRoute) and route.path.startswith("/api/v1/"):
            assert any(item.call is dependencies.context for item in route.dependant.dependencies), route.path


async def test_rate_limit_returns_remaining_window(monkeypatch):
    from contextlib import asynccontextmanager

    from app.core import rate_limit as limits

    @asynccontextmanager
    async def transaction():
        yield

    db = SimpleNamespace(scalar=AsyncMock(return_value=6), begin=transaction)

    @asynccontextmanager
    async def connection():
        yield db

    monkeypatch.setattr(limits, "rate_session_factory", lambda: connection)
    monkeypatch.setattr(rate_storage, "clock", AsyncMock(return_value=datetime.fromtimestamp(121, UTC)))
    with pytest.raises(DomainError) as error:
        await limits.rate_limit("synthetic-test-scope", 5, 60)
    assert error.value.details == {"retry_after_seconds": 59}
