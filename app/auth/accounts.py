"""Realm-scoped account lookup and serialized password changes."""

from sqlalchemy import func, select

from app.auth.passwords import password_valid
from app.core.errors import require
from app.database.models import User


async def lock_email(db, email):
    # Serialize same-email creation/reset across both realms, including absent rows.
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(email, 0))))


async def distinct_password(db, email, password, *, admin):
    other = await db.scalar(select(User).where(func.lower(User.email) == email, User.is_admin.is_(not admin)))
    valid = (
        other is None or not other.password_hash or not await password_valid(other.password_hash, password)
    )
    require(valid, "PASSWORD_UNAVAILABLE", "Choose a different password for this account.", 422)
