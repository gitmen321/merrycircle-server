from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi import Request
from pydantic import SecretStr, ValidationError

from app.auth.dependencies import Context
from app.auth.mfa import decrypt_secret, encrypt_secret, matching_step, verify_factor
from app.auth.sessions import kind_for
from app.core.config import settings
from app.core.errors import DomainError
from app.schemas.api import AdminLogin


@pytest.mark.parametrize(
    "path,header,expected",
    [
        ("/api/v1/auth/session", "admin", "web"),
        ("/api/v1/me", "admin", "web"),
        ("/api/v1/admin/auth/session", "web", "admin"),
        ("/api/v1/admin/events", "web", "admin"),
    ],
)
def test_realm_is_derived_only_from_route(path, header, expected):
    request = Request({"type": "http", "path": path, "headers": [(b"x-merrycircle-app", header.encode())]})
    assert kind_for(request) == expected


@pytest.mark.parametrize(
    "admin,kind,allowed",
    [(False, "web", True), (True, "web", False), (True, "admin", False), (False, "admin", False)],
)
def test_user_guard_rejects_admin_accounts_and_admin_sessions(admin, kind, allowed):
    user = SimpleNamespace(is_admin=admin, suspended=False)
    ctx = Context(user, None, kind)
    if allowed:
        assert ctx.authenticated() is user
    else:
        with pytest.raises(DomainError):
            ctx.authenticated()


def test_mfa_encryption_and_missing_key_fail_closed(monkeypatch):
    monkeypatch.setattr(settings(), "admin_mfa_encryption_key", SecretStr(Fernet.generate_key().decode()))
    secret = pyotp.random_base32()
    encrypted = encrypt_secret(secret)
    assert secret not in encrypted and decrypt_secret(encrypted) == secret
    monkeypatch.setattr(settings(), "admin_mfa_encryption_key", SecretStr(""))
    with pytest.raises(DomainError) as exc:
        decrypt_secret(encrypted)
    assert exc.value.status == 503


async def test_totp_accepts_once_and_rejects_replay(monkeypatch):
    monkeypatch.setattr(settings(), "admin_mfa_encryption_key", SecretStr(Fernet.generate_key().decode()))
    now = datetime(2026, 12, 27, 10, 0, tzinfo=UTC)
    secret = pyotp.random_base32()
    code = pyotp.TOTP(secret).at(now)
    step = matching_step(secret, code, now)
    user = SimpleNamespace(admin_mfa_secret=encrypt_secret(secret), admin_mfa_last_step=step - 1)
    data = AdminLogin(email="admin@example.com", password="synthetic-password", otp_code=code)
    assert await verify_factor(None, user, data, now)
    assert not await verify_factor(None, user, data, now)
    assert matching_step(secret, "abcdef", now) is None
    assert matching_step(secret, pyotp.TOTP(secret).at(now.timestamp() - 90), now) is None


async def test_recovery_code_consumption_marks_record_used():
    now = datetime.now(UTC)
    code = SimpleNamespace(used_at=None)
    db = SimpleNamespace(scalar=AsyncMock(return_value=code))
    user = SimpleNamespace(id="synthetic-admin", admin_mfa_secret="encrypted", admin_mfa_last_step=0)
    data = AdminLogin(email="admin@example.com", password="synthetic-password", recovery_code="a" * 32)
    assert await verify_factor(db, user, data, now)
    assert code.used_at == now


def test_login_schema_cannot_set_privileges():
    with pytest.raises(ValidationError):
        AdminLogin(email="a@example.com", password="password", is_admin=True)
