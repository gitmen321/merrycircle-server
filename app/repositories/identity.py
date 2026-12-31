"Shared account/session persistence used by authentication boundaries."

from sqlalchemy import func, select

from app.database.models import AdminRecoveryCode, Session, User
from app.repositories.base import BaseRepository


class IdentityRepository(BaseRepository):
    async def lock_email(self, email: str):
        await self._session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(email, 0))))

    async def other_realm_account(self, email: str, *, admin: bool):
        return await self._session.scalar(
            select(User).where(func.lower(User.email) == email, User.is_admin.is_(not admin))
        )

    async def session_by_digest(self, token_hash: str):
        return await self._session.scalar(select(Session).where(Session.token_hash == token_hash))

    async def lock_unused_admin_recovery_code(self, user_id, token_hash: str):
        return await self._session.scalar(
            select(AdminRecoveryCode)
            .where(
                AdminRecoveryCode.user_id == user_id,
                AdminRecoveryCode.token_hash == token_hash,
                AdminRecoveryCode.used_at.is_(None),
            )
            .with_for_update()
        )
