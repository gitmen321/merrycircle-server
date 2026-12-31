"Auth persistence; shares the request transaction and never commits."

from sqlalchemy import func, select, update

from app.auth.passwords import digest
from app.database.models import RecoveryToken, Session, User
from app.repositories.base import BaseRepository


class AuthRepository(BaseRepository):
    async def user_email_exists(self, email):
        return await self._session.scalar(
            select(User.id).where(func.lower(User.email) == email, User.is_admin.is_(False))
        )

    async def account_by_email(self, admin, email):
        return await self._session.scalar(
            select(User).where(func.lower(User.email) == email, User.is_admin.is_(admin))
        )

    async def lock_account(self, user):
        return await self._session.scalar(
            select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True)
        )

    async def recovery_by_token(self, data):
        return await self._session.scalar(
            select(RecoveryToken).where(RecoveryToken.token_hash == digest(data.token))
        )

    async def lock_recovery(self, token):
        return await self._session.scalar(
            select(RecoveryToken)
            .where(RecoveryToken.id == token.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def consume_recovery_tokens(self, user):
        return await self._session.execute(
            update(RecoveryToken).where(RecoveryToken.user_id == user.id).values(used=True)
        )

    async def revoke_account_sessions(self, user):
        return await self._session.execute(
            update(Session).where(Session.user_id == user.id).values(revoked=True)
        )
