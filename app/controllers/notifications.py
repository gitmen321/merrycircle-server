"""HTTP input/output adapter; business decisions stay in services."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.context import Context
from app.repositories.notifications import NotificationsRepository
from app.schemas.api import ReadInput
from app.services.notifications import NotificationsService


class NotificationsController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.notifications_service = NotificationsService(NotificationsRepository(db), ctx)

    async def notifications(
        self,
        page: int = 1,
        page_size: int = 20,
        pagination: str = "offset",
        cursor: str | None = None,
        include_total: bool = False,
    ):
        return await self.notifications_service.notifications(
            page=page, page_size=page_size, pagination=pagination, cursor=cursor, include_total=include_total
        )

    async def read_notification(self, notification_id: UUID, data: ReadInput):
        return await self.notifications_service.read_notification(notification_id=notification_id, data=data)
