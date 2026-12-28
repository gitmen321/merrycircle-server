"""Administrator second factors. Secrets never leave the operator enrollment flow."""

import json
import logging

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from app.auth.passwords import digest
from app.core.config import settings
from app.core.errors import DomainError
from app.database.models import AdminRecoveryCode


def cipher():
    try:
        return Fernet(settings().admin_mfa_encryption_key.get_secret_value().encode())
    except (ValueError, TypeError):
        raise DomainError(
            "ADMIN_AUTH_UNAVAILABLE", "Administrator sign-in is temporarily unavailable.", 503
        ) from None


def encrypt_secret(secret):
    return cipher().encrypt(secret.encode()).decode()


def decrypt_secret(encrypted):
    try:
        return cipher().decrypt(encrypted.encode()).decode()
    except (InvalidToken, ValueError, UnicodeError):
        raise DomainError(
            "ADMIN_AUTH_UNAVAILABLE", "Administrator sign-in is temporarily unavailable.", 503
        ) from None


def matching_step(secret, code, now):
    if not code or len(code) != 6 or not code.isascii() or not code.isdigit():
        return None
    totp = pyotp.TOTP(secret)
    step = int(now.timestamp()) // 30
    for candidate in (step, step - 1, step + 1):
        if pyotp.utils.strings_equal(totp.at(candidate * 30), code):
            return candidate
    return None


async def verify_factor(db, user, data, now):
    # Caller locks the account row. Both TOTP and recovery consumption are atomic.
    if not user.admin_mfa_secret or user.admin_mfa_last_step < 0:
        return False
    if data.recovery_code:
        row = await db.scalar(
            select(AdminRecoveryCode)
            .where(
                AdminRecoveryCode.user_id == user.id,
                AdminRecoveryCode.token_hash == digest(data.recovery_code),
                AdminRecoveryCode.used_at.is_(None),
            )
            .with_for_update()
        )
        if row is None:
            return False
        row.used_at = now
        logging.getLogger("merrycircle").warning(
            json.dumps(
                {
                    "code": "ADMIN_RECOVERY_CODE_ACCEPTED",
                    "actor_id": str(user.id),
                }
            )
        )
        return True
    step = matching_step(decrypt_secret(user.admin_mfa_secret), data.otp_code, now)
    if step is None or step <= user.admin_mfa_last_step:
        return False
    user.admin_mfa_last_step = step
    return True
