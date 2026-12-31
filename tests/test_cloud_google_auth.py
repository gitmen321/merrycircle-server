import asyncio
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.auth.google import GoogleProfile
from app.auth.passwords import digest
from app.controllers import google_auth
from app.core.config import settings
from app.database.models import GoogleIdentity, Session, User
from tests.test_cloud_admin_auth import browser

pytestmark = pytest.mark.integration


@pytest.fixture
def google_provider(monkeypatch):
    monkeypatch.setattr(settings(), "google_client_id", "synthetic-web.apps.googleusercontent.com")
    proofs = {}

    async def verify(value):
        return proofs[value]

    monkeypatch.setattr(google_auth, "verify_google_token", verify)
    return proofs


async def proof(client, proofs, *, purpose="login", email=None, subject=None):
    response = await client.post("/api/v1/auth/google/challenge", json={"purpose": purpose})
    assert response.status_code == 200, response.text
    key = secrets.token_urlsafe(24)
    proofs[key] = GoogleProfile(
        subject=subject or secrets.token_hex(16),
        email=email or secrets.token_hex(8) + "@gmail.com",
        name="Synthetic Google Guest",
        nonce=response.json()["nonce"],
        authoritative_email=True,
    )
    return key


async def test_google_signup_existing_login_and_password_login_remain_separate(world, google_provider):
    async with browser() as client:
        key = await proof(client, google_provider)
        result = await client.post(
            "/api/v1/auth/google/login", json={"credential": key, "adult_attested": True}
        )
        assert result.status_code == 200, result.text
        account = result.json()["user"]
        assert account["is_admin"] is False and account["email_verified"] is True
        assert "Max-Age=604800" in result.headers["set-cookie"]
        uid = UUID(account["id"])
        client.headers["X-CSRF-Token"] = result.json()["csrf_token"]
        assert (await client.get("/api/v1/me")).status_code == 200
        assert (await client.get("/api/v1/admin/events")).status_code in (401, 403)
        await client.post("/api/v1/auth/logout")
    async with world["factory"]() as db:
        assert (await db.get(User, uid)).password_hash is None
    async with browser() as client:
        assert (
            await client.post(
                "/api/v1/auth/login",
                json={"email": account["email"], "password": "merrycircle-unknown-account-placeholder"},
            )
        ).status_code == 401
        previous = google_provider[key]
        key = await proof(client, google_provider, email=str(previous.email), subject=previous.subject)
        again = await client.post("/api/v1/auth/google/login", json={"credential": key})
        assert again.status_code == 200 and again.json()["user"]["id"] == str(uid)


async def test_google_does_not_silently_link_matching_existing_email(world, google_provider):
    async with browser() as client:
        key = await proof(client, google_provider, email=world["users"][1].email)
        result = await client.post(
            "/api/v1/auth/google/login", json={"credential": key, "adult_attested": True}
        )
        assert result.status_code == 409 and result.json()["error"]["code"] == "GOOGLE_LINK_REQUIRED"
    async with world["factory"]() as db:
        assert (
            await db.scalar(select(GoogleIdentity.id).where(GoogleIdentity.user_id == world["users"][1].id))
            is None
        )


async def test_authenticated_password_confirmed_link_rotates_session(world, google_provider):
    client = world["a"]
    old_cookie = client.cookies.get("mc_web")
    key = await proof(client, google_provider, purpose="link", email=world["users"][1].email)
    assert (
        await client.post("/api/v1/auth/google/link", json={"credential": key, "password": "incorrect"})
    ).status_code == 401
    result = await client.post(
        "/api/v1/auth/google/link", json={"credential": key, "password": "test-password-long"}
    )
    assert result.status_code == 200, result.text
    assert client.cookies.get("mc_web") != old_cookie
    client.headers["X-CSRF-Token"] = result.json()["csrf_token"]
    assert (await client.get("/api/v1/auth/google/status")).json()["linked"] is True


async def test_concurrent_callback_replay_succeeds_once(world, google_provider):
    async with browser() as client:
        key = await proof(client, google_provider)
        results = await asyncio.gather(
            *(
                client.post("/api/v1/auth/google/login", json={"credential": key, "adult_attested": True})
                for _ in range(2)
            )
        )
        assert sorted(row.status_code for row in results) == [200, 401], [r.text for r in results]
        async with world["factory"]() as db:
            assert (
                await db.scalar(
                    select(func.count())
                    .select_from(GoogleIdentity)
                    .where(GoogleIdentity.subject == google_provider[key].subject)
                )
                == 1
            )


async def test_nonce_cannot_cross_browser_and_link_requires_matching_email(world, google_provider):
    async with browser() as a, browser() as b:
        key = await proof(a, google_provider)
        await proof(b, google_provider)
        assert (
            await b.post("/api/v1/auth/google/login", json={"credential": key, "adult_attested": True})
        ).status_code == 401
    key = await proof(world["a"], google_provider, purpose="link", email=world["users"][1].email)
    google_provider[key] = google_provider[key].model_copy(update={"email": "different-user@gmail.com"})
    assert (
        await world["a"].post(
            "/api/v1/auth/google/link", json={"credential": key, "password": "test-password-long"}
        )
    ).status_code == 422


async def test_signup_attestation_and_expired_nonce_are_enforced(world, google_provider):
    async with browser() as client:
        key = await proof(client, google_provider)
        denied = await client.post("/api/v1/auth/google/login", json={"credential": key})
        assert denied.status_code == 409 and denied.json()["error"]["code"] == "GOOGLE_SIGNUP_REQUIRED"
        async with world["factory"]() as db, db.begin():
            row = await db.scalar(
                select(Session).where(Session.token_hash == digest(client.cookies.get("mc_web")))
            )
            row.google_nonce_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        assert (
            await client.post("/api/v1/auth/google/login", json={"credential": key, "adult_attested": True})
        ).status_code == 401


async def test_google_only_creates_guest_even_if_email_matches_admin(world, google_provider):
    async with browser() as client:
        key = await proof(client, google_provider, email=world["users"][3].email)
        result = await client.post(
            "/api/v1/auth/google/login", json={"credential": key, "adult_attested": True}
        )
        assert result.status_code == 200 and result.json()["user"]["is_admin"] is False
        assert result.json()["user"]["id"] != str(world["users"][3].id)
    assert (
        await world["admin"].post("/api/v1/auth/google/challenge", json={"purpose": "link"})
    ).status_code in (401, 403)


async def test_disabled_google_and_suspended_account_fail_closed(world, google_provider, monkeypatch):
    monkeypatch.setattr(settings(), "google_client_id", "")
    async with browser() as client:
        assert (await client.get("/api/v1/auth/google/config")).json()["enabled"] is False
        assert (await client.post("/api/v1/auth/google/challenge", json={})).status_code == 503
    monkeypatch.setattr(settings(), "google_client_id", "synthetic-web.apps.googleusercontent.com")
    client = world["a"]
    key = await proof(client, google_provider, purpose="link", email=world["users"][1].email)
    assert (
        await client.post(
            "/api/v1/auth/google/link", json={"credential": key, "password": "test-password-long"}
        )
    ).status_code == 200
    async with world["factory"]() as db, db.begin():
        (await db.get(User, world["users"][1].id)).suspended = True
    previous = google_provider[key]
    async with browser() as anonymous:
        key = await proof(anonymous, google_provider, email=str(previous.email), subject=previous.subject)
        assert (
            await anonymous.post("/api/v1/auth/google/login", json={"credential": key})
        ).status_code == 401
