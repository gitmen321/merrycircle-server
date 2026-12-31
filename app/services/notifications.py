from uuid import UUID

from app.core.errors import require
from app.database.models import (
    Notification,
)
from app.repositories.notifications import NotificationsRepository
from app.schemas.api import (
    NotificationView,
    ReadInput,
)
from app.services.base import BaseService


class NotificationsService(BaseService):
    repository_type = NotificationsRepository
    repository: NotificationsRepository

    async def read_notification(self, notification_id: UUID, data: ReadInput):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()
        row = await repository.get(Notification, notification_id)
        require(row and row.user_id == user.id)
        row.read = data.read
        return NotificationView.model_validate(row, from_attributes=True)

    async def notifications(
        self, page: int, page_size: int, pagination="offset", cursor=None, include_total=False
    ):
        user = self.ctx.authenticated()
        rows, metadata = await self.repository.inbox_page(
            page, page_size, pagination, cursor, include_total, actor_id=user.id
        )
        return {
            "items": [NotificationView.model_validate(row, from_attributes=True) for row in rows],
            **metadata,
        }
