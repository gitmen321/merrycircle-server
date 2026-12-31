"Notifications persistence; shares the request transaction and never commits."

from sqlalchemy import select

from app.database.models import Notification
from app.database.pagination import paginate
from app.repositories.base import BaseRepository


class NotificationsRepository(BaseRepository):
    async def inbox_page(
        self, page: int, page_size: int, pagination="offset", cursor=None, include_total=False, *, actor_id
    ):
        db = self._session
        stmt = select(Notification).where(Notification.user_id == actor_id)
        rows, metadata = await paginate(
            db,
            stmt,
            Notification,
            Notification.created_at,
            scope="notifications",
            filters=[],
            actor=actor_id,
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )
        return (rows, metadata)
