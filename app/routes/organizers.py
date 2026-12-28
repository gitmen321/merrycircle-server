from uuid import UUID

from fastapi import APIRouter, Header, Query

from app.auth.dependencies import USER as CTX
from app.database.connection import DB
from app.schemas.api import (
    AttendeeView,
    CheckInInput,
    CursorResponse,
    EventDraft,
    EventStatisticsView,
    EventUpdate,
    EventView,
    InvitationInput,
    OrganizerInput,
    OrganizerView,
    PageResponse,
    Reason,
    Result,
)
from app.services.bookings import BookingsService
from app.services.events import EventsService
from app.services.gifts import GiftsService
from app.services.invitations import InvitationsService
from app.services.organizers import OrganizersService

router = APIRouter(prefix="/api/v1")


@router.get("/me/organizer-profile", response_model=OrganizerView | None, tags=["Identity and organizations"])
async def my_organizer(db: DB, ctx: CTX):
    return await OrganizersService(db, ctx).my_organizer()


@router.put("/me/organizer-profile", response_model=OrganizerView, tags=["Identity and organizations"])
async def save_organizer(data: OrganizerInput, db: DB, ctx: CTX):
    return await OrganizersService(db, ctx).save_organizer(data=data)


@router.post(
    "/me/organizer-reviews", response_model=Result, status_code=201, tags=["Identity and organizations"]
)
async def request_review(db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    return await OrganizersService(db, ctx).request_review(idempotency_key=idempotency_key)


@router.get(
    "/host/events",
    response_model=PageResponse[EventView] | CursorResponse[EventView],
    response_model_exclude_none=True,
    tags=["Events and invitations"],
)
async def host_events(
    db: DB,
    ctx: CTX,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    pagination: str = Query("offset", pattern="^(offset|cursor)$"),
    cursor: str | None = Query(None, max_length=1600),
    include_total: bool = False,
):
    return await EventsService(db, ctx).host_events(
        page=page, page_size=page_size, pagination=pagination, cursor=cursor, include_total=include_total
    )


@router.post(
    "/events",
    response_model=EventView,
    response_model_exclude_none=True,
    status_code=201,
    tags=["Events and invitations"],
)
async def create_event(data: EventDraft, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    return await EventsService(db, ctx).create_event(data=data, idempotency_key=idempotency_key)


@router.patch(
    "/events/{event_id}",
    response_model=EventView,
    response_model_exclude_none=True,
    tags=["Events and invitations"],
)
async def edit_event(
    event_id: UUID, data: EventUpdate, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    return await EventsService(db, ctx).edit_event(
        event_id=event_id, data=data, idempotency_key=idempotency_key
    )


@router.post(
    "/events/{event_id}/publish",
    response_model=EventView,
    response_model_exclude_none=True,
    tags=["Events and invitations"],
)
async def publish(event_id: UUID, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    return await EventsService(db, ctx).publish(event_id=event_id, idempotency_key=idempotency_key)


@router.get("/events/{event_id}/invitations", tags=["Events and invitations"])
async def invitations(event_id: UUID, db: DB, ctx: CTX):
    return await InvitationsService(db, ctx).invitations(event_id=event_id)


@router.post("/events/{event_id}/invitations", status_code=201, tags=["Events and invitations"])
async def create_invitation(
    event_id: UUID, data: InvitationInput, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    return await InvitationsService(db, ctx).create_invitation(
        event_id=event_id, data=data, idempotency_key=idempotency_key
    )


@router.delete("/invitations/{invitation_id}", status_code=204, tags=["Events and invitations"])
async def revoke_invitation(invitation_id: UUID, db: DB, ctx: CTX):
    return await InvitationsService(db, ctx).revoke_invitation(invitation_id=invitation_id)


@router.post("/events/{event_id}/cancel", response_model=Result, tags=["Bookings and simulated checkout"])
async def cancel_event(
    event_id: UUID, data: Reason, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    return await BookingsService(db, ctx).cancel_event(
        event_id=event_id, data=data, idempotency_key=idempotency_key
    )


@router.get(
    "/events/{event_id}/attendees",
    response_model=PageResponse[AttendeeView] | CursorResponse[AttendeeView],
    tags=["Bookings and simulated checkout"],
)
async def attendees(
    event_id: UUID,
    db: DB,
    ctx: CTX,
    search: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    pagination: str = Query("offset", pattern="^(offset|cursor)$"),
    cursor: str | None = Query(None, max_length=1600),
    include_total: bool = False,
):
    return await BookingsService(db, ctx).attendees(
        event_id=event_id,
        search=search,
        page=page,
        page_size=page_size,
        pagination=pagination,
        cursor=cursor,
        include_total=include_total,
    )


@router.post(
    "/bookings/{booking_id}/check-in", response_model=Result, tags=["Bookings and simulated checkout"]
)
async def check_in(
    booking_id: UUID, data: CheckInInput, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    return await BookingsService(db, ctx).check_in(
        booking_id=booking_id, data=data, idempotency_key=idempotency_key
    )


@router.get(
    "/events/{event_id}/statistics",
    response_model=EventStatisticsView,
    tags=["Bookings and simulated checkout"],
)
async def event_statistics(event_id: UUID, db: DB, ctx: CTX):
    return await BookingsService(db, ctx).event_statistics(event_id=event_id)


@router.post("/events/{event_id}/gift-draw", response_model=Result, tags=["Private gift exchange"])
async def draw(event_id: UUID, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    return await GiftsService(db, ctx).draw(event_id=event_id, idempotency_key=idempotency_key)
