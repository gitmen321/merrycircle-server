"""HTTP input/output adapter; business decisions stay in services."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.context import Context
from app.repositories.events import EventsRepository
from app.schemas.api import ReportInput
from app.services.events import EventsService


class EventsController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.events_service = EventsService(EventsRepository(db), ctx)

    async def discovery(
        self,
        city: str = "",
        category: str = "",
        theme: str = "",
        price: str = "",
        gift: bool = False,
        date_from: str = "",
        date_to: str = "",
        page: int = 1,
        page_size: int = 20,
        sort: str = "date",
        pagination: str = "offset",
        cursor: str | None = None,
        include_total: bool = False,
    ):
        return await self.events_service.discovery(
            city=city,
            category=category,
            theme=theme,
            price=price,
            gift=gift,
            date_from=date_from,
            date_to=date_to,
            page=page,
            page_size=page_size,
            sort=sort,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )

    async def detail(self, event_id: UUID):
        return await self.events_service.detail(event_id=event_id)

    async def report(self, event_id: UUID, data: ReportInput, idempotency_key: str | None = None):
        return await self.events_service.report(event_id=event_id, data=data, idempotency_key=idempotency_key)
