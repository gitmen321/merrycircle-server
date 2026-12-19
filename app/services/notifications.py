from uuid import UUID

from sqlalchemy import func, select

from app.core.errors import require
from app.database.models import (
    Notification,
)
from app.schemas.api import (
    NotificationView,
    ReadInput,
)
from app.services.base import BaseService


class NotificationsService(BaseService):
    async def notifications(self, page: int, page_size: int):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        stmt = select(Notification).where(Notification.user_id == user.id)
        total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = (
            await db.scalars(
                stmt.order_by(Notification.created_at.desc(), Notification.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return {
            "items": [NotificationView.model_validate(n, from_attributes=True) for n in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    async def read_notification(self, notification_id: UUID, data: ReadInput):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        row = await db.get(Notification, notification_id)
        require(row and row.user_id == user.id)
        row.read = data.read
        return NotificationView.model_validate(row, from_attributes=True)
