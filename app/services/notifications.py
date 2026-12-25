from uuid import UUID

from sqlalchemy import select

from app.core.errors import require
from app.database.models import (
    Notification,
)
from app.database.pagination import paginate
from app.schemas.api import (
    NotificationView,
    ReadInput,
)
from app.services.base import BaseService


class NotificationsService(BaseService):
    async def notifications(
        self, page: int, page_size: int, pagination="offset", cursor=None, include_total=False
    ):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        stmt = select(Notification).where(Notification.user_id == user.id)
        rows, metadata = await paginate(
            db,
            stmt,
            Notification,
            Notification.created_at,
            scope="notifications",
            filters=[],
            actor=user.id,
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )
        return {
            "items": [NotificationView.model_validate(n, from_attributes=True) for n in rows],
            **metadata,
        }

    async def read_notification(self, notification_id: UUID, data: ReadInput):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        row = await db.get(Notification, notification_id)
        require(row and row.user_id == user.id)
        row.read = data.read
        return NotificationView.model_validate(row, from_attributes=True)
