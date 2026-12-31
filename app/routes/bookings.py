from uuid import UUID

from fastapi import APIRouter, Header, Query

from app.auth.dependencies import USER as CTX
from app.controllers.bookings import BookingsController
from app.database.connection import DB
from app.schemas.api import (
    BookingView,
    Checkout,
    CursorResponse,
    PageResponse,
)

router = APIRouter(prefix="/api/v1")


@router.get(
    "/me/bookings",
    response_model=PageResponse[BookingView] | CursorResponse[BookingView],
    response_model_exclude_none=True,
    tags=["Bookings and simulated checkout"],
)
async def my_bookings(
    db: DB,
    ctx: CTX,
    period: str = "upcoming",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    pagination: str = Query("offset", pattern="^(offset|cursor)$"),
    cursor: str | None = Query(None, max_length=1600),
    include_total: bool = False,
):
    return await BookingsController(db, ctx).my_bookings(
        period=period,
        page=page,
        page_size=page_size,
        pagination=pagination,
        cursor=cursor,
        include_total=include_total,
    )


@router.get(
    "/bookings/{booking_id}",
    response_model=BookingView,
    response_model_exclude_none=True,
    tags=["Bookings and simulated checkout"],
)
async def booking_detail(booking_id: UUID, db: DB, ctx: CTX):
    return await BookingsController(db, ctx).booking_detail(booking_id=booking_id)


@router.post(
    "/events/{event_id}/bookings",
    response_model=BookingView,
    response_model_exclude_none=True,
    status_code=201,
    tags=["Bookings and simulated checkout"],
)
async def reserve(event_id: UUID, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    return await BookingsController(db, ctx).reserve(event_id=event_id, idempotency_key=idempotency_key)


@router.post(
    "/bookings/{booking_id}/simulated-checkout",
    response_model=BookingView,
    response_model_exclude_none=True,
    tags=["Bookings and simulated checkout"],
)
async def checkout(
    booking_id: UUID, data: Checkout, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    return await BookingsController(db, ctx).checkout(
        booking_id=booking_id, data=data, idempotency_key=idempotency_key
    )


@router.post(
    "/bookings/{booking_id}/cancel",
    response_model=BookingView,
    response_model_exclude_none=True,
    tags=["Bookings and simulated checkout"],
)
async def cancel_booking(booking_id: UUID, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    return await BookingsController(db, ctx).cancel_booking(
        booking_id=booking_id, idempotency_key=idempotency_key
    )
