"""HTTP input/output adapter; business decisions stay in services."""

from uuid import UUID

from fastapi import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.context import Context
from app.repositories.gifts import GiftsRepository
from app.schemas.api import Preferences
from app.services.gifts import GiftsService


class GiftsController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.gifts_service = GiftsService(GiftsRepository(db), ctx)

    async def gift_status(self, event_id: UUID, response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        return await self.gifts_service.gift_status(event_id=event_id)

    async def enroll(self, event_id: UUID, data: Preferences):
        return await self.gifts_service.enroll(event_id=event_id, data=data)

    async def leave(self, event_id: UUID):
        return await self.gifts_service.leave(event_id=event_id)

    async def recipient(self, event_id: UUID, response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Vary"] = "Cookie"
        return await self.gifts_service.recipient(event_id=event_id)

    async def withdrawal(self, event_id: UUID, idempotency_key: str | None = None):
        return await self.gifts_service.withdrawal(event_id=event_id, idempotency_key=idempotency_key)
