from uuid import UUID

from fastapi import APIRouter, Header, Query

from app.auth.dependencies import CTX, USER
from app.controllers.events import EventsController
from app.database.connection import DB
from app.schemas.api import (
    CursorResponse,
    EventView,
    PageResponse,
    ReportInput,
    Result,
)

router = APIRouter(prefix="/api/v1")


@router.get(
    "/events",
    response_model=PageResponse[EventView] | CursorResponse[EventView],
    response_model_exclude_none=True,
    tags=["Events and invitations"],
)
async def discovery(
    db: DB,
    ctx: CTX,
    city: str = "",
    category: str = "",
    theme: str = "",
    price: str = "",
    gift: bool = False,
    date_from: str = "",
    date_to: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    sort: str = "date",
    pagination: str = Query("offset", pattern="^(offset|cursor)$"),
    cursor: str | None = Query(None, max_length=1600),
    include_total: bool = False,
):
    return await EventsController(db, ctx).discovery(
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


@router.get(
    "/events/{event_id}",
    response_model=EventView,
    response_model_exclude_none=True,
    tags=["Events and invitations"],
)
async def detail(event_id: UUID, db: DB, ctx: CTX):
    return await EventsController(db, ctx).detail(event_id=event_id)


@router.post(
    "/events/{event_id}/reports", response_model=Result, status_code=201, tags=["Events and invitations"]
)
async def report(
    event_id: UUID, data: ReportInput, db: DB, ctx: USER, idempotency_key: str | None = Header(None)
):
    return await EventsController(db, ctx).report(
        event_id=event_id, data=data, idempotency_key=idempotency_key
    )
