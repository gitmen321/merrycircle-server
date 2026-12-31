"""HTTP input/output adapter; business decisions stay in services."""

from uuid import UUID

from fastapi import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.context import Context
from app.policies.rate_limits import MediaRatePolicy
from app.repositories.media import MediaRepository
from app.schemas.media import CoverUploadInput
from app.services.media import MediaService


class MediaController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.media_service = MediaService(MediaRepository(db), ctx)

    async def create_intent(
        self, data: CoverUploadInput, response: Response, idempotency_key: str | None = None
    ):
        response.headers["Cache-Control"] = "private, no-store"
        user = await self.media_service.prepare_intent(data.event_id)
        await MediaRatePolicy.upload(user.id)
        return await self.media_service.create_intent(data, idempotency_key, user)

    async def complete(self, asset_id: UUID, response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        asset = await self.media_service.prepare_completion(asset_id)
        if asset.state != "READY":
            await MediaRatePolicy.verify(self.ctx.authenticated().id)
        return await self.media_service.complete(asset)
