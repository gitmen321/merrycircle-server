"Organizers persistence; shares the request transaction and never commits."

from sqlalchemy import select

from app.database.models import Organizer, User
from app.repositories.base import BaseRepository


class OrganizersRepository(BaseRepository):
    async def profile_for_account(self, user):
        return await self._session.scalar(select(Organizer).where(Organizer.user_id == user.id))

    async def lock_account(self, user):
        return await self._session.scalar(
            select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True)
        )

    async def lock_profile(self, user):
        return await self._session.scalar(
            select(Organizer)
            .where(Organizer.user_id == user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
