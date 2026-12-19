from app.schemas.api import (
    ProfileUpdate,
)
from app.services.base import BaseService
from app.services.identity_helpers import user_view


class UsersService(BaseService):
    async def me(self):
        ctx = self.ctx
        return user_view(ctx.authenticated())

    async def edit_me(self, data: ProfileUpdate):
        ctx = self.ctx
        user = ctx.authenticated()
        user.display_name = data.display_name
        return user_view(user)
