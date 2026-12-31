"Google Auth persistence; shares the request transaction and never commits."

from sqlalchemy import func, select

from app.database.models import GoogleIdentity, Session, User
from app.repositories.base import BaseRepository


class GoogleAuthRepository(BaseRepository):
    async def lock_challenge_session(self, ctx):
        return await self._session.scalar(
            select(Session)
            .where(Session.id == ctx.session.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def identity_by_subject(self, profile):
        return await self._session.scalar(
            select(GoogleIdentity).where(GoogleIdentity.subject == profile.subject)
        )

    async def lock_identity_account(self, identity):
        return await self._session.scalar(
            select(User)
            .where(User.id == identity.user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def user_email_exists(self, email):
        return await self._session.scalar(
            select(User.id).where(func.lower(User.email) == email, User.is_admin.is_(False))
        )

    async def linked_identity_id(self, user):
        return await self._session.scalar(select(GoogleIdentity.id).where(GoogleIdentity.user_id == user.id))

    async def lock_link_account(self, current):
        return await self._session.scalar(
            select(User)
            .where(User.id == current.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def identity_for_account(self, user):
        return await self._session.scalar(select(GoogleIdentity).where(GoogleIdentity.user_id == user.id))
