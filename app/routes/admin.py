from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Header, Query

from app.auth.dependencies import ADMIN as CTX
from app.controllers.admin import AdminController
from app.database.connection import DB
from app.schemas.api import (
    Decision,
    Reason,
    Result,
    StatisticsView,
)

router = APIRouter(prefix="/api/v1")


@router.get("/admin/statistics", response_model=StatisticsView, tags=["Notifications and administration"])
@router.get("/admin/revenue", response_model=StatisticsView, tags=["Notifications and administration"])
async def admin_statistics(
    db: DB, ctx: CTX, seed: str = "all", date_from: datetime | None = None, date_to: datetime | None = None
):
    return await AdminController(db, ctx).admin_statistics(seed=seed, date_from=date_from, date_to=date_to)


@router.get("/admin/{directory}", tags=["Notifications and administration"])
async def directory_list(
    directory: str,
    db: DB,
    ctx: CTX,
    search: str = "",
    status: str = "",
    city: str = "",
    sort: str = "newest",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    pagination: str = Query("offset", pattern="^(offset|cursor)$"),
    cursor: str | None = Query(None, max_length=1600),
    include_total: bool = False,
):
    return await AdminController(db, ctx).directory_list(
        directory=directory,
        search=search,
        status=status,
        city=city,
        sort=sort,
        page=page,
        page_size=page_size,
        pagination=pagination,
        cursor=cursor,
        include_total=include_total,
    )


@router.get("/admin/{directory}/{record_id}", tags=["Notifications and administration"])
async def directory_detail(directory: str, record_id: UUID, db: DB, ctx: CTX):
    return await AdminController(db, ctx).directory_detail(directory=directory, record_id=record_id)


@router.post(
    "/admin/reviews/{review_id}/decision", response_model=Result, tags=["Notifications and administration"]
)
async def review_decision(
    review_id: UUID, data: Decision, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    return await AdminController(db, ctx).review_decision(
        review_id=review_id, data=data, idempotency_key=idempotency_key
    )


@router.post(
    "/admin/{directory}/{record_id}/{action_name}",
    response_model=Result,
    tags=["Notifications and administration"],
)
async def moderate(
    directory: str,
    record_id: UUID,
    action_name: str,
    data: Reason,
    db: DB,
    ctx: CTX,
    idempotency_key: str | None = Header(None),
):
    return await AdminController(db, ctx).moderate(
        directory=directory,
        record_id=record_id,
        action_name=action_name,
        data=data,
        idempotency_key=idempotency_key,
    )
