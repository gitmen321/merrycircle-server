"""HTTP input/output adapter; business decisions stay in services."""

from fastapi import Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.controllers.cookies import attach_session, clear_session
from app.core.client_identity import client_identity
from app.domain.context import Context
from app.policies.rate_limits import AuthRatePolicy
from app.repositories.auth import AuthRepository
from app.schemas.api import AdminLogin, Login, Recovery, Registration
from app.services.auth import AuthService


class AuthController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.auth_service = AuthService(AuthRepository(db), ctx)

    async def current_session(self, request: Request, response: Response):
        if self.ctx.session is None:
            await AuthRatePolicy.session(client_identity(request))
        result = await self.auth_service.current_session()
        attach_session(response, result.grant)
        return result.view

    async def register(self, data: Registration, request: Request, response: Response):
        await AuthRatePolicy.register(client_identity(request))
        result = await self.auth_service.register(data)
        attach_session(response, result.grant)
        return result.view

    async def login(self, data: Login, request: Request, response: Response):
        await AuthRatePolicy.password_login(client_identity(request), self.ctx.kind, str(data.email))
        user = await self.auth_service.authenticate_password(data, admin=False)
        result = await self.auth_service.complete_login(user, data, admin=False)
        attach_session(response, result.grant)
        return result.view

    async def admin_login(self, data: AdminLogin, request: Request, response: Response):
        await AuthRatePolicy.password_login(client_identity(request), self.ctx.kind, str(data.email))
        user = await self.auth_service.authenticate_password(data, admin=True)
        await AuthRatePolicy.admin_factor(user.id)
        result = await self.auth_service.complete_login(user, data, admin=True)
        attach_session(response, result.grant)
        return result.view

    async def logout(self, response: Response):
        await self.auth_service.logout()
        clear_session(response, self.ctx.kind)

    async def complete_recovery(self, data: Recovery, request: Request):
        await AuthRatePolicy.recovery(client_identity(request), data.token)
        return await self.auth_service.complete_recovery(data=data)
