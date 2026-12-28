import asyncio
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pyotp
import pytest
from sqlalchemy import func, select

from app.auth.mfa import decrypt_secret
from app.auth.passwords import digest, password_valid
from app.database.models import AdminRecoveryCode, RecoveryToken, Session, User
from app.main import app

pytestmark = pytest.mark.integration


@asynccontextmanager
async def browser(admin=False):
    peer = f"198.51.{secrets.randbelow(255)}.{secrets.randbelow(254) + 1}"
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(peer, 1234)),
        base_url="http://test",
        headers={"Origin": "http://localhost:5174" if admin else "http://localhost:5173"},
    )
    result = await client.get("/api/v1/admin/auth/session" if admin else "/api/v1/auth/session")
    assert result.status_code == 200, result.text
    client.headers["X-CSRF-Token"] = result.json()["csrf_token"]
    try:
        yield client
    finally:
        await client.aclose()


async def payload(world):
    async with world["factory"]() as db:
        user = await db.get(User, world["users"][3].id)
        code = pyotp.TOTP(decrypt_secret(user.admin_mfa_secret)).now()
        return {"email": user.email, "password": "test-password-long", "otp_code": code}


async def test_account_matrix_and_same_email_independent_credentials(world):
    data = await payload(world)
    async with browser() as user_client, browser(admin=True) as admin_client:
        rejected = await user_client.post(
            "/api/v1/auth/login", json={k: data[k] for k in ("email", "password")}
        )
        assert rejected.status_code == 401
        ordinary = await admin_client.post(
            "/api/v1/admin/auth/login",
            json={
                "email": world["users"][1].email,
                "password": "test-password-long",
                "otp_code": data["otp_code"],
            },
        )
        assert ordinary.status_code == 401
        missing_factor = await admin_client.post(
            "/api/v1/admin/auth/login", json={"email": data["email"], "password": data["password"]}
        )
        assert missing_factor.status_code == 401
        signup = await user_client.post(
            "/api/v1/auth/register",
            json={
                "email": data["email"],
                "password": "different-user-password",
                "display_name": "Independent guest",
                "adult_attested": True,
            },
        )
        assert signup.status_code == 201, signup.text
        assert signup.json()["user"]["is_admin"] is False
        assert signup.json()["user"]["id"] != str(world["users"][3].id)
        user_client.headers["X-CSRF-Token"] = signup.json()["csrf_token"]
        assert (await user_client.get("/api/v1/admin/events")).status_code in (401, 403)
        signed = await admin_client.post("/api/v1/admin/auth/login", json=data)
        assert signed.status_code == 200, signed.text
        admin_client.headers["X-CSRF-Token"] = signed.json()["csrf_token"]
        assert signed.json()["user"]["is_admin"] is True
        assert (await admin_client.get("/api/v1/admin/events")).status_code == 200
        assert (await admin_client.get("/api/v1/me")).status_code in (401, 403)
        await admin_client.post("/api/v1/admin/auth/logout")
        assert (await user_client.get("/api/v1/me")).status_code == 200


async def test_same_email_cannot_reuse_admin_password(world):
    data = await payload(world)
    async with browser() as client:
        response = await client.post(
            "/api/v1/auth/register",
            json={
                "email": data["email"],
                "password": data["password"],
                "display_name": "Separate account",
                "adult_attested": True,
            },
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "PASSWORD_UNAVAILABLE"


async def test_concurrent_mfa_code_and_recovery_code_are_single_use(world):
    data = await payload(world)
    async with browser(admin=True) as a, browser(admin=True) as b:
        one, two = await asyncio.gather(
            a.post("/api/v1/admin/auth/login", json=data), b.post("/api/v1/admin/auth/login", json=data)
        )
        assert sorted([one.status_code, two.status_code]) == [200, 401], (one.text, two.text)
    recovery = secrets.token_urlsafe(24)
    async with world["factory"]() as db, db.begin():
        db.add(AdminRecoveryCode(user_id=world["users"][3].id, token_hash=digest(recovery)))
    data.pop("otp_code")
    data["recovery_code"] = recovery
    async with browser(admin=True) as a, browser(admin=True) as b:
        one, two = await asyncio.gather(
            a.post("/api/v1/admin/auth/login", json=data), b.post("/api/v1/admin/auth/login", json=data)
        )
        assert sorted([one.status_code, two.status_code]) == [200, 401], (one.text, two.text)


async def test_mfa_incomplete_and_legacy_admin_sessions_are_rejected(world):
    uid = world["users"][3].id
    async with world["factory"]() as db, db.begin():
        user = await db.get(User, uid)
        user.admin_mfa_secret = None
    assert (await world["admin"].get("/api/v1/admin/events")).status_code == 401
    data = {"email": world["users"][3].email, "password": "test-password-long", "otp_code": "123456"}
    async with browser(admin=True) as client:
        assert (await client.post("/api/v1/admin/auth/login", json=data)).status_code == 401


async def test_user_recovery_cannot_reset_admin_and_injection_cannot_bypass_login(world):
    raw = secrets.token_urlsafe(32)
    async with world["factory"]() as db, db.begin():
        db.add(
            RecoveryToken(
                user_id=world["users"][3].id,
                token_hash=digest(raw),
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )
        )
    async with browser() as client:
        reset = await client.post(
            "/api/v1/auth/recovery/complete", json={"token": raw, "password": "not-an-admin-reset-password"}
        )
        assert reset.status_code == 422
        assert (
            await client.post("/api/v1/auth/login", json={"email": "' OR 1=1 --", "password": "anything"})
        ).status_code == 422
    listing = await world["admin"].get(
        "/api/v1/admin/users", params={"search": "' OR 1=1; DROP TABLE users; --"}
    )
    assert listing.status_code == 200 and listing.json()["items"] == []
    async with world["factory"]() as db:
        assert await db.scalar(select(func.count()).select_from(User)) >= 4


async def test_admin_cookie_cannot_be_relabelled_as_user_session(world):
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    async with world["factory"]() as db, db.begin():
        db.add(
            Session(
                user_id=world["users"][3].id,
                kind="web",
                token_hash=digest(token),
                csrf_token=csrf,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        cookies={"mc_web": token},
        headers={"Origin": "http://localhost:5173", "X-MerryCircle-App": "admin"},
    ) as client:
        for path in ("/me", "/host/events", "/organizations", "/me/bookings", "/notifications"):
            assert (await client.get("/api/v1" + path)).status_code == 401


async def test_different_recovery_tokens_for_one_user_cannot_race_or_reset_twice(world):
    uid = world["users"][1].id
    tokens = [secrets.token_urlsafe(32) for _ in range(2)]
    passwords = ["first-new-user-password", "second-new-user-password"]
    async with world["factory"]() as db, db.begin():
        db.add_all(
            RecoveryToken(
                user_id=uid, token_hash=digest(raw), expires_at=datetime.now(UTC) + timedelta(minutes=5)
            )
            for raw in tokens
        )
    async with browser() as a, browser() as b:
        results = await asyncio.gather(
            a.post("/api/v1/auth/recovery/complete", json={"token": tokens[0], "password": passwords[0]}),
            b.post("/api/v1/auth/recovery/complete", json={"token": tokens[1], "password": passwords[1]}),
        )
    assert sorted(result.status_code for result in results) == [200, 422], [r.text for r in results]
    async with world["factory"]() as db:
        user = await db.get(User, uid)
        winner = next(i for i, result in enumerate(results) if result.status_code == 200)
        assert await password_valid(user.password_hash, passwords[winner])
        assert (
            await db.scalar(
                select(func.count())
                .select_from(RecoveryToken)
                .where(RecoveryToken.user_id == uid, RecoveryToken.used.is_(False))
            )
            == 0
        )
    assert (await world["a"].get("/api/v1/me")).status_code == 401
