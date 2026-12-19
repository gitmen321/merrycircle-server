from uuid import UUID

from fastapi import APIRouter, Query

from app.auth.dependencies import CTX
from app.database.connection import DB
from app.schemas.api import (
    NotificationView,
    PageResponse,
    ReadInput,
)
from app.services.notifications import NotificationsService

router = APIRouter(prefix="/api/v1")


@router.get(
    "/notifications", response_model=PageResponse[NotificationView], tags=["Notifications and administration"]
)
async def notifications(
    db: DB, ctx: CTX, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)
):
    return await NotificationsService(db, ctx).notifications(page=page, page_size=page_size)


@router.patch(
    "/notifications/{notification_id}",
    response_model=NotificationView,
    tags=["Notifications and administration"],
)
async def read_notification(notification_id: UUID, data: ReadInput, db: DB, ctx: CTX):
    return await NotificationsService(db, ctx).read_notification(notification_id=notification_id, data=data)
