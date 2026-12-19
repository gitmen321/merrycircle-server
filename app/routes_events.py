import hmac
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, Query
from sqlalchemy import and_, func, or_, select

from .config import settings
from .db import clock
from .domain import validate_event
from .errors import require
from .models import Booking, Event, Invitation, Membership, Organizer, Redemption, Report, User, Venue
from .schemas import (
    EventDraft,
    EventUpdate,
    EventView,
    InvitationInput,
    PageResponse,
    ReportInput,
    Result,
    TokenInput,
)
from .security import CTX, DB, digest
from .services import command, event_view, get_event, notify, occupied_predicate

router = APIRouter(prefix="/api/v1", tags=["Events and invitations"])


@router.get("/events", response_model=PageResponse[EventView], response_model_exclude_none=True)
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
):
    now = await clock(db)
    stmt = select(Event).join(User, Event.owner_id == User.id).join(Organizer, Organizer.user_id == User.id)
    stmt = stmt.where(
        Event.status == "PUBLISHED",
        Event.suspended.is_(False),
        User.suspended.is_(False),
        Event.visibility == "PUBLIC",
        Event.ends_at > now,
    )
    if settings().public_review_required:
        stmt = stmt.where(Organizer.review_status == "VERIFIED")
    if city:
        stmt = stmt.where(func.lower(Event.city) == city.lower())
    if category:
        stmt = stmt.where(Event.category == category)
    if theme:
        require(
            theme in {"christmas", "new_year", "coffee", "custom"},
            "INVALID_THEME",
            "Choose a valid theme.",
            422,
        )
        stmt = stmt.where(Event.theme == theme)
    if price == "free":
        stmt = stmt.where(Event.ticket_price_paise == 0)
    elif price == "paid":
        stmt = stmt.where(Event.ticket_price_paise > 0)
    if gift:
        stmt = stmt.where(Event.gift_enabled.is_(True))
    from datetime import datetime

    try:
        for value, lower in [(date_from, True), (date_to, False)]:
            if value:
                parsed = datetime.fromisoformat(value)
                require(
                    parsed.tzinfo is not None, "INVALID_DATE", "Date filters need a timezone offset.", 422
                )
                stmt = stmt.where(Event.starts_at >= parsed if lower else Event.starts_at <= parsed)
    except ValueError:
        require(False, "INVALID_DATE", "Use an ISO date with timezone offset.", 422)
    require(sort in {"date", "newest", "price"}, "INVALID_SORT", "Choose date, newest or price.", 422)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    ordering = {
        "date": Event.starts_at,
        "newest": Event.created_at.desc(),
        "price": Event.ticket_price_paise,
    }[sort]
    rows = (
        await db.scalars(stmt.order_by(ordering, Event.id).offset((page - 1) * page_size).limit(page_size))
    ).all()
    return {
        "items": [await event_view(db, e, ctx.user) for e in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get("/host/events", response_model=PageResponse[EventView], response_model_exclude_none=True)
async def host_events(db: DB, ctx: CTX, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    user = ctx.authenticated()
    organizations = select(Membership.organization_id).where(
        Membership.user_id == user.id, Membership.role.in_(["OWNER", "MANAGER"])
    )
    stmt = select(Event).where(
        or_(
            and_(Event.organization_id.is_(None), Event.owner_id == user.id),
            Event.organization_id.in_(organizations),
        )
    )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (
        await db.scalars(
            stmt.order_by(Event.created_at.desc(), Event.id).offset((page - 1) * page_size).limit(page_size)
        )
    ).all()
    return {
        "items": [await event_view(db, e, user) for e in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/events/{event_id}", response_model=EventView, response_model_exclude_none=True)
async def detail(event_id: UUID, db: DB, ctx: CTX):
    return await event_view(db, await get_event(db, event_id, ctx.user), ctx.user)


async def organization_permission(db, organization_id, user):
    if organization_id:
        require(
            await db.scalar(
                select(Membership.id).where(
                    Membership.organization_id == organization_id,
                    Membership.user_id == user.id,
                    Membership.role.in_(["OWNER", "MANAGER"]),
                )
            )
        )


@router.post("/events", response_model=EventView, response_model_exclude_none=True, status_code=201)
async def create_event(data: EventDraft, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    user = ctx.authenticated()

    async def auth():
        await organization_permission(db, data.organization_id, user)

    async def action():
        require(
            await db.scalar(select(Organizer.id).where(Organizer.user_id == user.id)),
            "ORGANIZER_PROFILE_REQUIRED",
            "Create your organizer profile first.",
            403,
        )
        await organization_permission(db, data.organization_id, user)
        values = data.model_dump(exclude={"venue"})
        event = Event(owner_id=user.id, **values)
        venue = Venue(**data.venue.model_dump())
        validate_event(event, venue, await clock(db))
        db.add(event)
        await db.flush()
        venue.event_id = event.id
        db.add(venue)
        await db.flush()
        return {"id": str(event.id)}

    result = await command(
        db, user, "create-event", idempotency_key, data.model_dump(mode="json"), auth, action
    )
    return await event_view(db, await db.get(Event, UUID(result["id"])), user)


@router.patch("/events/{event_id}", response_model=EventView, response_model_exclude_none=True)
async def edit_event(
    event_id: UUID, data: EventUpdate, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    user = ctx.authenticated()

    async def auth():
        await get_event(db, event_id, user, management=True)

    async def action():
        event = await get_event(db, event_id, user, management=True, lock=True)
        require(
            event.version == data.version, "STALE_VERSION", "Another edit was saved. Reload before saving."
        )
        require(event.status in {"DRAFT", "PUBLISHED"}, "EVENT_READ_ONLY", "This event is read-only.")
        fields = data.model_dump(exclude_unset=True, exclude={"version", "venue"})
        # Nullable schedule fields support drafts; nonnullable fields must not be null.
        nullable = {
            "organization_id",
            "starts_at",
            "ends_at",
            "booking_deadline",
            "cancellation_deadline",
            "gift_opt_in_deadline",
            "planned_draw_time",
        }
        require(
            all(v is not None or k in nullable for k, v in fields.items()),
            "INVALID_FIELD",
            "A required field cannot be empty.",
            422,
        )
        if event.status != "DRAFT":
            require(
                "organization_id" not in fields or fields["organization_id"] == event.organization_id,
                "OWNERSHIP_FROZEN",
                "Organization cannot change after publication.",
            )
            require(
                "timezone" not in fields or fields["timezone"] == event.timezone,
                "TIMEZONE_FROZEN",
                "Time zone cannot change after publication.",
            )
        await organization_permission(db, fields.get("organization_id", event.organization_id), user)
        now = await clock(db)
        occupied = await db.scalar(
            select(func.count())
            .select_from(Booking)
            .where(Booking.event_id == event.id, occupied_predicate(now))
        )
        require(
            fields.get("capacity", event.capacity) >= occupied,
            "CAPACITY_OCCUPIED",
            f"At least {occupied} seats are booked or held.",
        )
        if event.drawn_at:
            frozen = {
                "gift_enabled",
                "gift_budget_paise",
                "gift_opt_in_deadline",
                "planned_draw_time",
                "gift_instructions",
            }
            require(
                all(fields[k] == getattr(event, k) for k in frozen & fields.keys()),
                "EXCHANGE_FROZEN",
                "Completed gift draws cannot be changed.",
            )
        venue = await db.scalar(select(Venue).where(Venue.event_id == event.id))
        changed = any(k in fields and fields[k] != getattr(event, k) for k in {"starts_at", "ends_at"})
        if "venue" in data.model_fields_set:
            changed = changed or any(
                value != getattr(venue, key) for key, value in data.venue.model_dump().items()
            )
        if event.status == "PUBLISHED" and "starts_at" in fields and fields["starts_at"] != event.starts_at:
            require(
                fields["starts_at"] and fields["starts_at"] > now,
                "INVALID_TIMING",
                "A changed start must be in the future.",
                422,
            )
        for key, value in fields.items():
            setattr(event, key, value)
        if "venue" in data.model_fields_set:
            for key, value in data.venue.model_dump().items():
                setattr(venue, key, value)
        validate_event(event, venue, now, publish=event.status == "PUBLISHED")
        event.version += 1
        await db.flush()
        if changed and event.status == "PUBLISHED":
            users = (
                await db.scalars(
                    select(Booking.user_id).where(Booking.event_id == event.id, Booking.state == "CONFIRMED")
                )
            ).all()
            for uid in users:
                await notify(
                    db,
                    uid,
                    "EVENT_CHANGED",
                    f"/events/{event.id}",
                    f"event-change:{event.id}:{event.version}:{uid}",
                )
        return {"id": str(event.id)}

    result = await command(
        db,
        user,
        f"edit-event:{event_id}",
        idempotency_key,
        data.model_dump(mode="json", exclude_unset=True),
        auth,
        action,
    )
    return await event_view(db, await db.get(Event, UUID(result["id"])), user)


@router.post("/events/{event_id}/publish", response_model=EventView, response_model_exclude_none=True)
async def publish(event_id: UUID, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    user = ctx.authenticated()

    async def auth():
        await get_event(db, event_id, user, management=True)

    async def action():
        event = await get_event(db, event_id, user, management=True, lock=True)
        require(event.status in {"DRAFT", "PUBLISHED"}, "EVENT_READ_ONLY", "This event cannot be published.")
        require(not event.suspended, "EVENT_SUSPENDED", "This event is suspended.")
        profile = await db.scalar(select(Organizer).where(Organizer.user_id == event.owner_id))
        owner = await db.get(User, event.owner_id)
        require(not owner.suspended, "HOST_SUSPENDED", "Host access is suspended.")
        require(
            event.visibility != "PUBLIC"
            or not settings().public_review_required
            or profile.review_status == "VERIFIED",
            "PUBLISH_REVIEW_REQUIRED",
            "Public events require Demo verification.",
            403,
        )
        venue = await db.scalar(select(Venue).where(Venue.event_id == event.id))
        validate_event(event, venue, await clock(db), publish=True, initial_publication=True)
        if event.status != "PUBLISHED":
            event.status = "PUBLISHED"
            event.version += 1
        return {"id": str(event.id)}

    await command(db, user, f"publish:{event_id}", idempotency_key, {}, auth, action)
    return await event_view(db, await db.get(Event, event_id), user)


@router.get("/events/{event_id}/invitations")
async def invitations(event_id: UUID, db: DB, ctx: CTX):
    await get_event(db, event_id, ctx.authenticated(), management=True)
    rows = (
        await db.execute(
            select(Invitation, Redemption.id)
            .outerjoin(Redemption, Invitation.id == Redemption.invitation_id)
            .where(Invitation.event_id == event_id)
            .order_by(Invitation.created_at.desc())
        )
    ).all()
    return {
        "items": [
            {"id": str(i.id), "expires_at": i.expires_at, "revoked": i.revoked, "redeemed": bool(r)}
            for i, r in rows
        ]
    }


@router.post("/events/{event_id}/invitations", status_code=201)
async def create_invitation(
    event_id: UUID, data: InvitationInput, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    user = ctx.authenticated()
    require(
        len(settings().secret_key) >= 32,
        "CONFIGURATION_REQUIRED",
        "The operator must configure a strong secret key.",
        503,
    )

    def token_for(invitation):
        return hmac.new(
            settings().secret_key.encode(), b"invitation:" + invitation.id.bytes + event_id.bytes, "sha256"
        ).hexdigest()

    async def auth():
        await get_event(db, event_id, user, management=True)

    async def action():
        event = await get_event(db, event_id, user, management=True, lock=True)
        now = await clock(db)
        expires = data.expires_at or min(
            now + timedelta(days=7), event.booking_deadline or now + timedelta(days=7)
        )
        require(
            expires.tzinfo is not None and now < expires <= (event.booking_deadline or expires),
            "INVALID_EXPIRY",
            "Choose an expiry before booking closes.",
            422,
        )
        invitation = Invitation(id=uuid4(), event_id=event.id, expires_at=expires)
        invitation.token_hash = digest(token_for(invitation))
        db.add(invitation)
        await db.flush()
        return {"id": str(invitation.id)}

    result = await command(
        db, user, f"create-invitation:{event_id}", idempotency_key, data.model_dump(mode="json"), auth, action
    )
    invitation = await db.get(Invitation, UUID(result["id"]))
    token = token_for(invitation)
    require(
        hmac.compare_digest(digest(token), invitation.token_hash),
        "INVITATION_KEY_ROTATED",
        "Create a new invitation after the operator's secret rotation.",
    )
    return {"id": str(invitation.id), "token": token, "expires_at": invitation.expires_at}


@router.delete("/invitations/{invitation_id}", status_code=204)
async def revoke_invitation(invitation_id: UUID, db: DB, ctx: CTX):
    user = ctx.authenticated()
    invitation = await db.get(Invitation, invitation_id)
    require(invitation is not None)
    await get_event(db, invitation.event_id, user, management=True, lock=True)
    invitation = await db.scalar(
        select(Invitation)
        .where(Invitation.id == invitation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    require(
        not await db.scalar(select(Redemption.id).where(Redemption.invitation_id == invitation_id)),
        "INVITATION_REDEEMED",
        "This invitation was already redeemed.",
    )
    invitation.revoked = True


@router.post("/invitations/context", response_model=Result)
async def invitation_context(data: TokenInput, db: DB, ctx: CTX):
    invitation = await db.scalar(select(Invitation).where(Invitation.token_hash == digest(data.token)))
    require(
        invitation and not invitation.revoked and invitation.expires_at > await clock(db),
        "INVITATION_INVALID",
        "This invitation is unavailable.",
        404,
    )
    ctx.session.pending_invitation_id = invitation.id
    return Result(status="INVITATION_READY")


@router.post("/invitations/redeem", response_model=Result)
async def redeem_invitation(db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    user = ctx.authenticated()
    invitation_id = ctx.session.pending_invitation_id
    require(invitation_id, "INVITATION_REQUIRED", "Open your invitation link again.", 422)

    async def auth():
        require(ctx.session.user_id == user.id)

    async def action():
        initial = await db.get(Invitation, invitation_id)
        require(initial is not None)
        event = await db.scalar(
            select(Event)
            .where(Event.id == initial.event_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        invitation = await db.scalar(
            select(Invitation)
            .where(Invitation.id == invitation_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        existing = await db.scalar(select(Redemption).where(Redemption.invitation_id == invitation.id))
        if existing:
            require(existing.user_id == user.id, "INVITATION_USED", "This invitation is unavailable.", 404)
        else:
            require(
                not invitation.revoked and invitation.expires_at > await clock(db),
                "INVITATION_INVALID",
                "This invitation is unavailable.",
                404,
            )
            require(
                event.status == "PUBLISHED" and not event.suspended,
                "EVENT_UNAVAILABLE",
                "The gathering is unavailable.",
            )
            db.add(Redemption(invitation_id=invitation.id, event_id=event.id, user_id=user.id))
        return {"id": str(event.id), "status": "ACCESS_GRANTED"}

    return await command(db, user, f"redeem:{invitation_id}", idempotency_key, {}, auth, action)


@router.post("/events/{event_id}/reports", response_model=Result, status_code=201)
async def report(
    event_id: UUID, data: ReportInput, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    user = ctx.authenticated()

    async def auth():
        await get_event(db, event_id, user)

    async def action():
        await get_event(db, event_id, user)
        row = Report(event_id=event_id, reporter_id=user.id, **data.model_dump())
        db.add(row)
        await db.flush()
        return Result(id=row.id, status="RECEIVED")

    return await command(db, user, f"report:{event_id}", idempotency_key, data.model_dump(), auth, action)
