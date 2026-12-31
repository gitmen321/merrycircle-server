from uuid import UUID

from app.core.errors import require
from app.database.models import Assignment, Enrollment, User
from app.domain.rules import gift_cycle
from app.repositories.gifts import GiftsRepository
from app.schemas.api import Preferences, RecipientView, Result
from app.services.base import BaseService
from app.services.shared import command, eligible, get_event, notify, withdraw_gift


class GiftsService(BaseService):
    repository_type = GiftsRepository
    repository: GiftsRepository

    async def gift_status(self, event_id: UUID):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()
        event = await get_event(repository, event_id, user)
        own = await self.repository.enrollment_for_guest(event, user)
        confirmed = bool(await self.repository.confirmed_booking_id(event, user))
        count = await self.repository.active_enrollment_count(event)
        withdrawn = await self.repository.withdrawn_enrollment_count(event)
        return {
            "enabled": event.gift_enabled,
            "confirmed_seat": confirmed,
            "drawn_at": event.drawn_at,
            "eligible_count": count,
            "withdrawal_count": withdrawn,
            "enrolled": bool(own and not own.withdrawn),
            "withdrawn": bool(own and own.withdrawn),
            "interests": own.interests if own else [],
            "hint": own.hint if own else "",
            "deadline": event.gift_opt_in_deadline,
            "planned_draw_time": event.planned_draw_time,
            "server_time": await repository.now(),
        }

    async def enroll(self, event_id: UUID, data: Preferences):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()
        event = await get_event(repository, event_id, user, lock=True)
        now = await eligible(repository, event)
        require(
            event.gift_enabled
            and event.gift_opt_in_deadline
            and now < event.gift_opt_in_deadline
            and not event.drawn_at,
            "ENROLLMENT_CLOSED",
            "Gift enrollment is closed.",
        )
        booking = await self.repository.confirmed_booking(event, user)
        require(booking, "CONFIRMED_SEAT_REQUIRED", "Confirm your seat before joining gifting.", 403)
        row = await self.repository.enrollment_for_guest(event, user)
        if row is None:
            row = Enrollment(event_id=event.id, user_id=user.id, booking_id=booking.id)
            repository.add(row)
        row.booking_id = booking.id
        row.interests, row.hint, row.withdrawn = list(dict.fromkeys(data.interests)), data.hint, False
        await repository.flush()
        return Result(id=row.id, status="ENROLLED")

    async def leave(self, event_id: UUID):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()
        event = await get_event(repository, event_id, user, lock=True)
        now = await repository.now()
        require(
            not event.drawn_at and event.gift_opt_in_deadline and now < event.gift_opt_in_deadline,
            "ENROLLMENT_CLOSED",
            "Enrollment closed. Use withdrawal if a draw is complete.",
        )
        await withdraw_gift(repository, event, user.id)
        return Result(status="LEFT_EXCHANGE")

    async def draw(self, event_id: UUID, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(repository, event_id, user, management=True)

        async def action():
            event = await get_event(repository, event_id, user, management=True, lock=True)
            if event.drawn_at:
                count = await self.repository.assignment_count(event)
                return {
                    "id": str(event.id),
                    "status": "DRAW_COMPLETE",
                    "count": count,
                    "already_completed": True,
                }
            now = await eligible(repository, event)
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
            rows = (await self.repository.eligible_enrollments(event)).all()
            for giver_id, recipient_id in gift_cycle([r.id for r in rows]):
                recipient = next(r for r in rows if r.id == recipient_id)
                account = await repository.get(User, recipient.user_id)
                repository.add(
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
                    repository,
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

        return await command(repository, user, f"draw:{event_id}", idempotency_key, {}, auth, action)

    async def recipient(self, event_id: UUID):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()
        event = await get_event(repository, event_id, user)
        require(
            event.drawn_at and not event.suspended and event.status not in {"CANCELLED"},
            "RECIPIENT_UNAVAILABLE",
            "Your exchange is not available.",
            404,
        )
        own = await self.repository.enrollment_for_guest(event, user)
        require(own is not None)
        assignment = await self.repository.assignment_for_giver(event, own)
        require(assignment is not None)
        target = await repository.get(Enrollment, assignment.recipient_id)
        return RecipientView(
            **assignment.recipient_snapshot,
            recipient_withdrawn=target.withdrawn,
            giver_withdrawn=own.withdrawn,
            gift_budget_paise=event.gift_budget_paise,
        )

    async def withdrawal(self, event_id: UUID, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(repository, event_id, user)

        async def action():
            event = await get_event(repository, event_id, user, lock=True)
            require(event.drawn_at, "DRAW_NOT_COMPLETE", "Use leave exchange before the draw.")
            await withdraw_gift(repository, event, user.id)
            return {"id": str(event.id), "status": "HOST_NOTIFIED"}

        return await command(repository, user, f"gift-withdraw:{event_id}", idempotency_key, {}, auth, action)
