from uuid import UUID

from fastapi import APIRouter, Header, Response
from sqlalchemy import func, select

from .db import clock
from .domain import gift_cycle
from .errors import require
from .models import Assignment, Booking, Enrollment, User
from .schemas import GiftStatusView, Preferences, RecipientView, Result
from .security import CTX, DB
from .services import command, eligible, get_event, notify, withdraw_gift

router = APIRouter(prefix="/api/v1", tags=["Private gift exchange"])


@router.get("/events/{event_id}/gift-status", response_model=GiftStatusView)
async def gift_status(event_id: UUID, db: DB, ctx: CTX, response: Response):
    user = ctx.authenticated()
    event = await get_event(db, event_id, user)
    own = await db.scalar(
        select(Enrollment).where(Enrollment.event_id == event.id, Enrollment.user_id == user.id)
    )
    count = await db.scalar(
        select(func.count())
        .select_from(Enrollment)
        .join(Booking, Booking.id == Enrollment.booking_id)
        .where(Enrollment.event_id == event.id, Enrollment.withdrawn.is_(False), Booking.state == "CONFIRMED")
    )
    withdrawn = await db.scalar(
        select(func.count())
        .select_from(Enrollment)
        .where(Enrollment.event_id == event.id, Enrollment.withdrawn.is_(True))
    )
    response.headers["Cache-Control"] = "private, no-store"
    return {
        "enabled": event.gift_enabled,
        "drawn_at": event.drawn_at,
        "eligible_count": count,
        "withdrawal_count": withdrawn,
        "enrolled": bool(own and not own.withdrawn),
        "withdrawn": bool(own and own.withdrawn),
        "interests": own.interests if own else [],
        "hint": own.hint if own else "",
        "deadline": event.gift_opt_in_deadline,
        "planned_draw_time": event.planned_draw_time,
        "server_time": await clock(db),
    }


@router.put("/events/{event_id}/gift-enrollment", response_model=Result)
async def enroll(event_id: UUID, data: Preferences, db: DB, ctx: CTX):
    user = ctx.authenticated()
    event = await get_event(db, event_id, user, lock=True)
    now = await eligible(db, event)
    require(
        event.gift_enabled
        and event.gift_opt_in_deadline
        and now < event.gift_opt_in_deadline
        and not event.drawn_at,
        "ENROLLMENT_CLOSED",
        "Gift enrollment is closed.",
    )
    booking = await db.scalar(
        select(Booking).where(
            Booking.event_id == event.id, Booking.user_id == user.id, Booking.state == "CONFIRMED"
        )
    )
    require(booking, "CONFIRMED_SEAT_REQUIRED", "Confirm your seat before joining gifting.", 403)
    row = await db.scalar(
        select(Enrollment).where(Enrollment.event_id == event.id, Enrollment.user_id == user.id)
    )
    if row is None:
        row = Enrollment(event_id=event.id, user_id=user.id, booking_id=booking.id)
        db.add(row)
    row.booking_id = booking.id
    row.interests, row.hint, row.withdrawn = list(dict.fromkeys(data.interests)), data.hint, False
    await db.flush()
    return Result(id=row.id, status="ENROLLED")


@router.delete("/events/{event_id}/gift-enrollment", response_model=Result)
async def leave(event_id: UUID, db: DB, ctx: CTX):
    user = ctx.authenticated()
    event = await get_event(db, event_id, user, lock=True)
    now = await clock(db)
    require(
        not event.drawn_at and event.gift_opt_in_deadline and now < event.gift_opt_in_deadline,
        "ENROLLMENT_CLOSED",
        "Enrollment closed. Use withdrawal if a draw is complete.",
    )
    await withdraw_gift(db, event, user.id)
    return Result(status="LEFT_EXCHANGE")


@router.post("/events/{event_id}/gift-draw", response_model=Result)
async def draw(event_id: UUID, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    user = ctx.authenticated()

    async def auth():
        await get_event(db, event_id, user, management=True)

    async def action():
        event = await get_event(db, event_id, user, management=True, lock=True)
        if event.drawn_at:
            count = await db.scalar(
                select(func.count()).select_from(Assignment).where(Assignment.event_id == event.id)
            )
            return {"id": str(event.id), "status": "DRAW_COMPLETE", "count": count, "already_completed": True}
        now = await eligible(db, event)
        require(
            event.gift_enabled
            and event.gift_opt_in_deadline
            and event.planned_draw_time
            and now >= event.gift_opt_in_deadline
            and now >= event.planned_draw_time
            and now < event.starts_at,
            "DRAW_TOO_EARLY",
            "Wait until enrollment and the planned draw time have passed.",
        )
        rows = (
            await db.scalars(
                select(Enrollment)
                .join(Booking, Enrollment.booking_id == Booking.id)
                .where(
                    Enrollment.event_id == event.id,
                    Enrollment.withdrawn.is_(False),
                    Booking.state == "CONFIRMED",
                )
                .order_by(Enrollment.id)
            )
        ).all()
        for giver_id, recipient_id in gift_cycle([r.id for r in rows]):
            recipient = next(r for r in rows if r.id == recipient_id)
            account = await db.get(User, recipient.user_id)
            db.add(
                Assignment(
                    event_id=event.id,
                    giver_id=giver_id,
                    recipient_id=recipient_id,
                    recipient_snapshot={
                        "display_name": account.display_name,
                        "interests": recipient.interests,
                        "hint": recipient.hint,
                    },
                )
            )
        event.drawn_at = now
        for row in rows:
            await notify(
                db,
                row.user_id,
                "GIFT_AVAILABLE",
                f"/events/{event.id}/gifts/reveal",
                f"gift-drawn:{event.id}:{row.user_id}",
            )
        return {
            "id": str(event.id),
            "status": "DRAW_COMPLETE",
            "count": len(rows),
            "already_completed": False,
        }

    return await command(db, user, f"draw:{event_id}", idempotency_key, {}, auth, action)


@router.get("/events/{event_id}/my-recipient", response_model=RecipientView)
async def recipient(event_id: UUID, db: DB, ctx: CTX, response: Response):
    user = ctx.authenticated()
    event = await get_event(db, event_id, user)
    require(
        event.drawn_at and not event.suspended and event.status not in {"CANCELLED"},
        "RECIPIENT_UNAVAILABLE",
        "Your exchange is not available.",
        404,
    )
    own = await db.scalar(
        select(Enrollment).where(Enrollment.event_id == event.id, Enrollment.user_id == user.id)
    )
    require(own is not None)
    assignment = await db.scalar(
        select(Assignment).where(Assignment.event_id == event.id, Assignment.giver_id == own.id)
    )
    require(assignment is not None)
    target = await db.get(Enrollment, assignment.recipient_id)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Cookie"
    return RecipientView(
        **assignment.recipient_snapshot,
        recipient_withdrawn=target.withdrawn,
        giver_withdrawn=own.withdrawn,
        gift_budget_paise=event.gift_budget_paise,
    )


@router.post("/events/{event_id}/gift-withdrawal", response_model=Result)
async def withdrawal(event_id: UUID, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    user = ctx.authenticated()

    async def auth():
        await get_event(db, event_id, user)

    async def action():
        event = await get_event(db, event_id, user, lock=True)
        require(event.drawn_at, "DRAW_NOT_COMPLETE", "Use leave exchange before the draw.")
        await withdraw_gift(db, event, user.id)
        return {"id": str(event.id), "status": "HOST_NOTIFIED"}

    return await command(db, user, f"gift-withdraw:{event_id}", idempotency_key, {}, auth, action)
