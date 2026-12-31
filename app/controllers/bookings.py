"""HTTP input/output adapter; business decisions stay in services."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.context import Context
from app.repositories.bookings import BookingsRepository
from app.schemas.api import Checkout
from app.services.bookings import BookingsService


class BookingsController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.bookings_service = BookingsService(BookingsRepository(db), ctx)

    async def my_bookings(
        self,
        period: str = "upcoming",
        page: int = 1,
        page_size: int = 20,
        pagination: str = "offset",
        cursor: str | None = None,
        include_total: bool = False,
    ):
        return await self.bookings_service.my_bookings(
            period=period,
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )

    async def booking_detail(self, booking_id: UUID):
        return await self.bookings_service.booking_detail(booking_id=booking_id)

    async def reserve(self, event_id: UUID, idempotency_key: str | None = None):
        return await self.bookings_service.reserve(event_id=event_id, idempotency_key=idempotency_key)

    async def checkout(self, booking_id: UUID, data: Checkout, idempotency_key: str | None = None):
        return await self.bookings_service.checkout(
            booking_id=booking_id, data=data, idempotency_key=idempotency_key
        )

    async def cancel_booking(self, booking_id: UUID, idempotency_key: str | None = None):
        return await self.bookings_service.cancel_booking(
            booking_id=booking_id, idempotency_key=idempotency_key
        )
