import secrets
from datetime import timedelta
from uuid import UUID

from app.core.config import settings
from app.core.errors import require
from app.database.models import Booking, CheckIn, Payment, Refund
from app.domain.payments import payments
from app.domain.rules import fee_paise
from app.repositories.bookings import BookingsRepository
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
    own_booking,
    reference,
    withdraw_gift,
)


async def cancel_seat(repository, event, booking, reason):
    repository = BookingsRepository.coerce(repository)
    if booking.state not in {"HELD", "CONFIRMED"}:
        return
    booking.state = "CANCELLED"
    booking.cancellation_reason = reason
    payment = await repository.lock_booking_payment(booking)
    if payment and payment.status == "SUCCEEDED":
        if not await repository.refund_for_payment(payment):
            repository.add(Refund(payment_id=payment.id, amount_paise=payment.amount_paise, reason=reason))
        payment.status = "REFUNDED"
    elif payment and payment.status == "PENDING":
        payment.status = "FAILED"
    await withdraw_gift(repository, event, booking.user_id)


class BookingsService(BaseService):
    repository_type = BookingsRepository
    repository: BookingsRepository

    async def booking_detail(self, booking_id: UUID):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()
        return await booking_view(repository, await own_booking(repository, booking_id, user), user)

    async def reserve(self, event_id: UUID, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(repository, event_id, user)

        async def action():
            event = await get_event(repository, event_id, user, lock=True)
            now = await eligible(repository, event)
            require(
                event.booking_deadline and now < event.booking_deadline,
                "BOOKING_CLOSED",
                "Bookings have closed.",
            )
            await expire_holds(repository, event.id, now)
            existing = await self.repository.active_booking_for_guest(event, user)
            require(not existing, "BOOKING_ALREADY_ACTIVE", "You already have a seat or an active hold.")
            occupied = await self.repository.occupied_seat_count(event, now)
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
            repository.add(booking)
            await repository.flush()
            if event.ticket_price_paise:
                repository.add(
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
                    repository,
                    user.id,
                    "BOOKING_CONFIRMED",
                    f"/bookings/{booking.id}",
                    f"confirmed:{booking.id}",
                )
            return {"id": str(booking.id)}

        result = await command(repository, user, f"reserve:{event_id}", idempotency_key, {}, auth, action)
        return await booking_view(repository, await repository.get(Booking, UUID(result["id"])), user)

    async def checkout(self, booking_id: UUID, data: Checkout, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await own_booking(repository, booking_id, user)

        async def action():
            booking = await own_booking(repository, booking_id, user)
            event = await get_event(repository, booking.event_id, user, lock=True)
            booking = await self.repository.lock_booking(booking_id)
            now = await eligible(repository, event)
            payment = await self.repository.lock_booking_payment(booking)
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
                    repository,
                    user.id,
                    "BOOKING_CONFIRMED",
                    f"/bookings/{booking.id}",
                    f"confirmed:{booking.id}",
                )
            return {"id": str(booking.id)}

        result = await command(
            repository, user, f"checkout:{booking_id}", idempotency_key, data.model_dump(), auth, action
        )
        return await booking_view(repository, await repository.get(Booking, UUID(result["id"])), user)

    async def cancel_booking(self, booking_id: UUID, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await own_booking(repository, booking_id, user)

        async def action():
            booking = await own_booking(repository, booking_id, user)
            event = await get_event(repository, booking.event_id, user, lock=True)
            booking = await self.repository.lock_booking(booking_id)
            if booking.state == "CANCELLED":
                return {"id": str(booking.id)}
            now = await repository.now()
            require(
                now < (event.cancellation_deadline or event.starts_at),
                "CANCELLATION_CLOSED",
                "The cancellation deadline has passed.",
            )
            require(
                not await self.repository.check_in_exists(booking),
                "ALREADY_CHECKED_IN",
                "Checked-in bookings cannot be cancelled.",
            )
            await cancel_seat(repository, event, booking, "Participant cancellation")
            return {"id": str(booking.id)}

        result = await command(
            repository, user, f"cancel-booking:{booking_id}", idempotency_key, {}, auth, action
        )
        return await booking_view(repository, await repository.get(Booking, UUID(result["id"])), user)

    async def cancel_event(self, event_id: UUID, data: Reason, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(repository, event_id, user, management=True)

        async def action():
            event = await get_event(repository, event_id, user, management=True, lock=True)
            require(event.status != "COMPLETED", "EVENT_READ_ONLY", "Completed events cannot be cancelled.")
            event.status = "CANCELLED"
            event.cancellation_reason = data.reason
            bookings = (await self.repository.lock_active_event_bookings(event)).all()
            for booking in bookings:
                await cancel_seat(repository, event, booking, "Event cancellation")
                await notify(
                    repository,
                    booking.user_id,
                    "EVENT_CANCELLED",
                    f"/bookings/{booking.id}",
                    f"cancel-event:{booking.id}",
                )
            return {"id": str(event.id), "status": "CANCELLED"}

        return await command(
            repository, user, f"cancel-event:{event_id}", idempotency_key, data.model_dump(), auth, action
        )

    async def check_in(self, booking_id: UUID, data: CheckInInput, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        from app.database.models import Audit

        user = ctx.authenticated()
        initial = await repository.get(Booking, booking_id)
        require(initial is not None)

        async def auth():
            await get_event(repository, initial.event_id, user, management=True)

        async def action():
            event = await get_event(repository, initial.event_id, user, management=True, lock=True)
            await eligible(repository, event)
            booking = await self.repository.lock_booking(booking_id)
            require(
                booking.state == "CONFIRMED", "BOOKING_NOT_CONFIRMED", "Only confirmed seats can check in."
            )
            existing = await self.repository.check_in_for_booking(booking)
            if existing:
                return {"id": str(existing.id), "status": "ALREADY_CHECKED_IN", "already_completed": True}
            now = await repository.now()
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
            repository.add(row)
            if not normal:
                repository.add(
                    Audit(
                        actor_id=user.id,
                        action="CHECKIN_OVERRIDE",
                        target_id=booking.id,
                        reason=data.override_reason,
                    )
                )
            await repository.flush()
            return {"id": str(row.id), "status": "CHECKED_IN"}

        return await command(
            repository, user, f"checkin:{booking_id}", idempotency_key, data.model_dump(), auth, action
        )

    async def event_statistics(self, event_id: UUID):
        repository = self.repository
        ctx = self.ctx
        from app.services.metrics import statistics

        await get_event(repository, event_id, ctx.authenticated(), management=True)
        return await statistics(repository, event_id=event_id)

    async def my_bookings(
        self, period: str, page: int, page_size: int, pagination="offset", cursor=None, include_total=False
    ):
        user = self.ctx.authenticated()
        require(
            period in {"past", "upcoming", "all"},
            "INVALID_FILTER",
            "Choose upcoming, past or all bookings.",
            422,
        )
        rows, metadata = await self.repository.bookings_page(
            period, page, page_size, pagination, cursor, include_total, actor_id=user.id
        )
        return {"items": await booking_views(self.repository, rows, user), **metadata}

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
        user = self.ctx.authenticated()
        await get_event(self.repository, event_id, user, management=True)
        rows, metadata = await self.repository.attendees_page(
            event_id, search, page, page_size, pagination, cursor, include_total, actor_id=user.id
        )
        return {
            "items": [
                {
                    "id": str(booking.id),
                    "display_name": name,
                    "reference": booking.display_reference,
                    "checked_in_at": checked,
                }
                for booking, name, checked in rows
            ],
            **metadata,
        }
