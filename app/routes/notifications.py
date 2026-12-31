from uuid import UUID

from fastapi import APIRouter, Query

from app.auth.dependencies import USER as CTX
from app.controllers.notifications import NotificationsController
from app.database.connection import DB
from app.schemas.api import (
    CursorResponse,
    NotificationView,
    PageResponse,
    ReadInput,
)

router = APIRouter(prefix="/api/v1")


@router.get(
    "/notifications",
    response_model=PageResponse[NotificationView] | CursorResponse[NotificationView],
    tags=["Notifications and administration"],
)
async def notifications(
    db: DB,
    ctx: CTX,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    pagination: str = Query("offset", pattern="^(offset|cursor)$"),
    cursor: str | None = Query(None, max_length=1600),
    include_total: bool = False,
):
    return await NotificationsController(db, ctx).notifications(
        page=page, page_size=page_size, pagination=pagination, cursor=cursor, include_total=include_total
    )


@router.patch(
    "/notifications/{notification_id}",
    response_model=NotificationView,
    tags=["Notifications and administration"],
)
async def read_notification(notification_id: UUID, data: ReadInput, db: DB, ctx: CTX):
    return await NotificationsController(db, ctx).read_notification(
        notification_id=notification_id, data=data
    )
