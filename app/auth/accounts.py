"""Realm-scoped account lookup and serialized password changes."""

from app.auth.passwords import password_valid
from app.core.errors import require
from app.repositories.identity import IdentityRepository


async def lock_email(db, email):
    # Serialize same-email creation/reset across both realms, including absent rows.
    await IdentityRepository.coerce(db).lock_email(email)


async def distinct_password(db, email, password, *, admin):
    other = await IdentityRepository.coerce(db).other_realm_account(email, admin=admin)
    valid = (
        other is None or not other.password_hash or not await password_valid(other.password_hash, password)
    )
    require(valid, "PASSWORD_UNAVAILABLE", "Choose a different password for this account.", 422)
