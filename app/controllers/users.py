"""HTTP input/output adapter; business decisions stay in services."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.context import Context
from app.repositories.base import BaseRepository
from app.schemas.api import ProfileUpdate
from app.services.users import UsersService


class UsersController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.users_service = UsersService(BaseRepository(db), ctx)

    async def me(self):
        return await self.users_service.me()

    async def edit_me(self, data: ProfileUpdate):
        return await self.users_service.edit_me(data=data)
