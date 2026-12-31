"""HTTP input/output adapter; business decisions stay in services."""

from fastapi import Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.google import verify_google_token
from app.controllers.cookies import attach_session
from app.core.client_identity import client_identity
from app.core.config import settings
from app.domain.context import Context
from app.policies.rate_limits import AuthRatePolicy
from app.repositories.google_auth import GoogleAuthRepository
from app.schemas.google_auth import GoogleChallengeInput, GoogleConfig, GoogleLink, GoogleLogin
from app.services.google_auth import GoogleAuthService


class GoogleAuthController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.google_auth_service = GoogleAuthService(GoogleAuthRepository(db), ctx)

    @staticmethod
    async def config():
        value = settings().google_client_id
        return GoogleConfig(enabled=bool(value), client_id=value or None)

    async def challenge(self, data: GoogleChallengeInput, request: Request):
        self.google_auth_service.validate_challenge(data)
        await AuthRatePolicy.google_challenge(client_identity(request))
        return await self.google_auth_service.challenge(data)

    async def login(self, data: GoogleLogin, request: Request, response: Response):
        self.google_auth_service.validate_login()
        identity = client_identity(request)
        await AuthRatePolicy.google_login(identity)
        profile = await verify_google_token(data.credential)
        await AuthRatePolicy.google_subject(identity, profile.subject)
        result = await self.google_auth_service.login(data, profile)
        attach_session(response, result.grant)
        return result.view

    async def status(self):
        return await self.google_auth_service.status()

    async def link(self, data: GoogleLink, request: Request, response: Response):
        self.google_auth_service.enabled()
        user = self.ctx.authenticated()
        await AuthRatePolicy.google_link(user.id)
        stored = await self.google_auth_service.confirm_link_password(data.password)
        profile = await verify_google_token(data.credential)
        result = await self.google_auth_service.link(data, profile, stored)
        attach_session(response, result.grant)
        return result.view
