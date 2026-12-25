import secrets
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select

from app.core.config import settings
from app.core.errors import require
from app.database.connection import clock
from app.database.models import Booking, CheckIn, Event, Payment, Refund
from app.database.pagination import paginate
from app.domain.payments import payments
from app.domain.rules import fee_paise
from app.schemas.api import (
    CheckInInput,
    Checkout,
    Reason,
)
from app.services.base import BaseService
from app.services.shared import (
    booking_view,
    booking_views,
    command,
    eligible,
    expire_holds,
    get_event,
    notify,
    occupied_predicate,
    own_booking,
    reference,
    withdraw_gift,
)


async def cancel_seat(db, event, booking, reason):
    if booking.state not in {"HELD", "CONFIRMED"}:
        return
    booking.state = "CANCELLED"
    booking.cancellation_reason = reason
    payment = await db.scalar(
        select(Payment)
        .where(Payment.booking_id == booking.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if payment and payment.status == "SUCCEEDED":
        if not await db.scalar(select(Refund.id).where(Refund.payment_id == payment.id)):
            db.add(Refund(payment_id=payment.id, amount_paise=payment.amount_paise, reason=reason))
        payment.status = "REFUNDED"
    elif payment and payment.status == "PENDING":
        payment.status = "FAILED"
    await withdraw_gift(db, event, booking.user_id)


class BookingsService(BaseService):
    async def my_bookings(
        self, period: str, page: int, page_size: int, pagination="offset", cursor=None, include_total=False
    ):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        now = await clock(db)
        stmt = select(Booking).join(Event, Booking.event_id == Event.id).where(Booking.user_id == user.id)
        if period == "past":
            stmt = stmt.where(Event.ends_at <= now)
        elif period == "upcoming":
            stmt = stmt.where(Event.ends_at > now)
        require(
            period in {"past", "upcoming", "all"},
            "INVALID_FILTER",
            "Choose upcoming, past or all bookings.",
            422,
        )
        rows, metadata = await paginate(
            db,
            stmt,
            Booking,
            Booking.created_at,
            scope="my-bookings",
            filters=[period],
            actor=user.id,
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )
        return {
            "items": await booking_views(db, rows, user),
            **metadata,
        }

    async def booking_detail(self, booking_id: UUID):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        return await booking_view(db, await own_booking(db, booking_id, user), user)

    async def reserve(self, event_id: UUID, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(db, event_id, user)

        async def action():
            event = await get_event(db, event_id, user, lock=True)
            now = await eligible(db, event)
            require(
                event.booking_deadline and now < event.booking_deadline,
                "BOOKING_CLOSED",
                "Bookings have closed.",
            )
            await expire_holds(db, event.id, now)
            existing = await db.scalar(
                select(Booking.id).where(
                    Booking.event_id == event.id,
                    Booking.user_id == user.id,
                    Booking.state.in_(["HELD", "CONFIRMED"]),
                )
            )
            require(not existing, "BOOKING_ALREADY_ACTIVE", "You already have a seat or an active hold.")
            occupied = await db.scalar(
                select(func.count())
                .select_from(Booking)
                .where(Booking.event_id == event.id, occupied_predicate(now))
            )
            require(occupied < event.capacity, "EVENT_SOLD_OUT", "This gathering is full.")
            fee = (
                fee_paise(event.ticket_price_paise, settings().platform_fee_bps)
                if event.ticket_price_paise
                else 0
            )
            booking = Booking(
                event_id=event.id,
                user_id=user.id,
                state="HELD" if event.ticket_price_paise else "CONFIRMED",
                hold_expires_at=now + timedelta(seconds=settings().hold_seconds)
                if event.ticket_price_paise
                else None,
                ticket_paise=event.ticket_price_paise,
                fee_paise=fee,
                total_paise=event.ticket_price_paise + fee,
                display_reference=reference(),
            )
            db.add(booking)
            await db.flush()
            if event.ticket_price_paise:
                db.add(
                    Payment(
                        booking_id=booking.id,
                        reference=secrets.token_hex(16),
                        amount_paise=booking.total_paise,
                        fee_paise=fee,
                        status="PENDING",
                    )
                )
            else:
                await notify(
                    db, user.id, "BOOKING_CONFIRMED", f"/bookings/{booking.id}", f"confirmed:{booking.id}"
                )
            return {"id": str(booking.id)}

        result = await command(db, user, f"reserve:{event_id}", idempotency_key, {}, auth, action)
        return await booking_view(db, await db.get(Booking, UUID(result["id"])), user)

    async def checkout(self, booking_id: UUID, data: Checkout, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await own_booking(db, booking_id, user)

        async def action():
            booking = await own_booking(db, booking_id, user)
            event = await get_event(db, booking.event_id, user, lock=True)
            booking = await db.scalar(
                select(Booking)
                .where(Booking.id == booking_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            now = await eligible(db, event)
            payment = await db.scalar(
                select(Payment)
                .where(Payment.booking_id == booking.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            require(payment is not None, "NOT_A_PRICED_BOOKING", "This booking does not need checkout.")
            if booking.state == "CONFIRMED" and payment.status == "SUCCEEDED":
                require(data.outcome == "SUCCESS", "PAYMENT_ALREADY_COMPLETED", "Checkout already succeeded.")
                return {"id": str(booking.id)}
            require(
                booking.state == "HELD" and booking.hold_expires_at > now,
                "HOLD_EXPIRED",
                "Your hold expired. Check availability to book again.",
            )
            outcome = payments.simulate(data.outcome)
            payment.status = outcome.status
            booking.state = outcome.booking_state
            if booking.state == "CONFIRMED":
                await notify(
                    db, user.id, "BOOKING_CONFIRMED", f"/bookings/{booking.id}", f"confirmed:{booking.id}"
                )
            return {"id": str(booking.id)}

        result = await command(
            db, user, f"checkout:{booking_id}", idempotency_key, data.model_dump(), auth, action
        )
        return await booking_view(db, await db.get(Booking, UUID(result["id"])), user)

    async def cancel_booking(self, booking_id: UUID, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await own_booking(db, booking_id, user)

        async def action():
            booking = await own_booking(db, booking_id, user)
            event = await get_event(db, booking.event_id, user, lock=True)
            booking = await db.scalar(
                select(Booking)
                .where(Booking.id == booking_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if booking.state == "CANCELLED":
                return {"id": str(booking.id)}
            now = await clock(db)
            require(
                now < (event.cancellation_deadline or event.starts_at),
                "CANCELLATION_CLOSED",
                "The cancellation deadline has passed.",
            )
            require(
                not await db.scalar(select(CheckIn.id).where(CheckIn.booking_id == booking.id)),
                "ALREADY_CHECKED_IN",
                "Checked-in bookings cannot be cancelled.",
            )
            await cancel_seat(db, event, booking, "Participant cancellation")
            return {"id": str(booking.id)}

        result = await command(db, user, f"cancel-booking:{booking_id}", idempotency_key, {}, auth, action)
        return await booking_view(db, await db.get(Booking, UUID(result["id"])), user)

    async def cancel_event(self, event_id: UUID, data: Reason, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(db, event_id, user, management=True)

        async def action():
            event = await get_event(db, event_id, user, management=True, lock=True)
            require(event.status != "COMPLETED", "EVENT_READ_ONLY", "Completed events cannot be cancelled.")
            event.status = "CANCELLED"
            event.cancellation_reason = data.reason
            bookings = (
                await db.scalars(
                    select(Booking)
                    .where(Booking.event_id == event.id, Booking.state.in_(["HELD", "CONFIRMED"]))
                    .order_by(Booking.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).all()
            for booking in bookings:
                await cancel_seat(db, event, booking, "Event cancellation")
                await notify(
                    db,
                    booking.user_id,
                    "EVENT_CANCELLED",
                    f"/bookings/{booking.id}",
                    f"cancel-event:{booking.id}",
                )
            return {"id": str(event.id), "status": "CANCELLED"}

        return await command(
            db, user, f"cancel-event:{event_id}", idempotency_key, data.model_dump(), auth, action
        )

    async def attendees(
        self,
        event_id: UUID,
        search: str,
        page: int,
        page_size: int,
        pagination="offset",
        cursor=None,
        include_total=False,
    ):
        db = self.db
        ctx = self.ctx
        from app.database.models import User

        user = ctx.authenticated()
        await get_event(db, event_id, user, management=True)
        stmt = (
            select(Booking, User.display_name, CheckIn.created_at)
            .join(User, Booking.user_id == User.id)
            .outerjoin(CheckIn, CheckIn.booking_id == Booking.id)
            .where(Booking.event_id == event_id, Booking.state == "CONFIRMED")
        )
        if search:
            stmt = stmt.where(
                User.display_name.ilike(f"%{search}%") | Booking.display_reference.ilike(f"%{search}%")
            )
        rows, metadata = await paginate(
            db,
            stmt,
            Booking,
            Booking.created_at if pagination == "cursor" else User.display_name,
            scope="attendees:" + str(event_id),
            filters=[search],
            actor=user.id,
            descending=pagination == "cursor",
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
            tuples=True,
            row_value=lambda row: row[0].created_at if pagination == "cursor" else row[1],
            row_id=lambda row: row[0].id,
        )
        return {
            "items": [
                {
                    "id": str(b.id),
                    "display_name": name,
                    "reference": b.display_reference,
                    "checked_in_at": checked,
                }
                for b, name, checked in rows
            ],
            **metadata,
        }

    async def check_in(self, booking_id: UUID, data: CheckInInput, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        from app.database.models import Audit

        user = ctx.authenticated()
        initial = await db.get(Booking, booking_id)
        require(initial is not None)

        async def auth():
            await get_event(db, initial.event_id, user, management=True)

        async def action():
            event = await get_event(db, initial.event_id, user, management=True, lock=True)
            await eligible(db, event)
            booking = await db.scalar(
                select(Booking)
                .where(Booking.id == booking_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            require(
                booking.state == "CONFIRMED", "BOOKING_NOT_CONFIRMED", "Only confirmed seats can check in."
            )
            existing = await db.scalar(select(CheckIn).where(CheckIn.booking_id == booking.id))
            if existing:
                return {"id": str(existing.id), "status": "ALREADY_CHECKED_IN", "already_completed": True}
            now = await clock(db)
            normal = event.starts_at - timedelta(hours=2) <= now <= event.ends_at
            require(
                normal or (data.override_reason and len(data.override_reason) >= 5),
                "CHECKIN_WINDOW",
                "Provide a reason to check in outside the normal window.",
                422,
            )
            row = CheckIn(
                booking_id=booking.id,
                actor_id=user.id,
                override_reason=data.override_reason if not normal else None,
            )
            db.add(row)
            if not normal:
                db.add(
                    Audit(
                        actor_id=user.id,
                        action="CHECKIN_OVERRIDE",
                        target_id=booking.id,
                        reason=data.override_reason,
                    )
                )
            await db.flush()
            return {"id": str(row.id), "status": "CHECKED_IN"}

        return await command(
            db, user, f"checkin:{booking_id}", idempotency_key, data.model_dump(), auth, action
        )

    async def event_statistics(self, event_id: UUID):
        db = self.db
        ctx = self.ctx
        from app.services.metrics import statistics

        await get_event(db, event_id, ctx.authenticated(), management=True)
        return await statistics(db, event_id=event_id)
