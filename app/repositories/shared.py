"Shared persistence; shares the request transaction and never commits."

from datetime import timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.database.models import (
    Assignment,
    Booking,
    CheckIn,
    CoverAsset,
    Enrollment,
    Event,
    Idempotency,
    Job,
    Membership,
    Organizer,
    Payment,
    Redemption,
    User,
    Venue,
)
from app.repositories.base import BaseRepository
from app.repositories.predicates import occupied_predicate


class SharedRepository(BaseRepository):
    async def event_for_access(self, event_id, *, lock=False):
        statement = select(Event).where(Event.id == event_id)
        if lock:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        return await self._session.scalar(statement)

    async def expire_event_holds(self, event_id, now):
        await self._session.execute(
            update(Booking)
            .where(
                Booking.event_id == event_id,
                Booking.state == "HELD",
                Booking.hold_expires_at <= now,
            )
            .values(state="EXPIRED")
        )
        expired_ids = select(Booking.id).where(Booking.event_id == event_id, Booking.state == "EXPIRED")
        await self._session.execute(
            update(Payment)
            .where(
                Payment.booking_id.in_(expired_ids),
                Payment.status == "PENDING",
            )
            .values(status="FAILED")
        )

    async def lock_idempotency(self, actor_id, operation, key_hash, fingerprint, now):
        await self._session.execute(
            insert(Idempotency)
            .values(
                actor_id=actor_id,
                operation=operation,
                key_hash=key_hash,
                fingerprint=fingerprint,
                expires_at=now + timedelta(days=7),
            )
            .on_conflict_do_nothing(index_elements=["actor_id", "operation", "key_hash"])
        )
        return await self._session.scalar(
            select(Idempotency)
            .where(
                Idempotency.actor_id == actor_id,
                Idempotency.operation == operation,
                Idempotency.key_hash == key_hash,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def enqueue_notification(self, user_id, kind, message, href, dedupe_key):
        await self._session.execute(
            insert(Job)
            .values(
                dedupe_key=dedupe_key,
                kind="NOTIFICATION",
                payload={"user_id": str(user_id), "kind": kind, "message": message, "href": href},
            )
            .on_conflict_do_nothing(index_elements=["dedupe_key"])
        )

    async def management_membership(self, event, user):
        return await self._session.scalar(
            select(Membership.id).where(
                Membership.organization_id == event.organization_id,
                Membership.user_id == user.id,
                Membership.role.in_(["OWNER", "MANAGER"]),
            )
        )

    async def previous_booking_id(self, event, user):
        return await self._session.scalar(
            select(Booking.id).where(Booking.event_id == event.id, Booking.user_id == user.id)
        )

    async def invitation_redemption_id(self, event, user):
        return await self._session.scalar(
            select(Redemption.id).where(Redemption.event_id == event.id, Redemption.user_id == user.id)
        )

    async def event_host_profile(self, event):
        return await self._session.scalar(select(Organizer).where(Organizer.user_id == event.owner_id))

    async def fail_pending_payments(self, booking_ids):
        await self._session.execute(
            update(Payment)
            .where(
                Payment.booking_id.in_(booking_ids),
                Payment.status == "PENDING",
            )
            .values(status="FAILED")
        )

    async def lock_event_holds(self, event):
        return await self._session.scalars(
            select(Booking)
            .where(Booking.event_id == event.id, Booking.state == "HELD")
            .order_by(Booking.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def event_venues(self, ids):
        return await self._session.scalars(select(Venue).where(Venue.event_id.in_(ids)))

    async def host_accounts(self, owner_ids):
        return await self._session.scalars(select(User).where(User.id.in_(owner_ids)))

    async def host_profiles(self, owner_ids):
        return await self._session.scalars(select(Organizer).where(Organizer.user_id.in_(owner_ids)))

    async def event_booking_counts(self, ids, now, user):
        return await self._session.execute(
            select(
                Booking.event_id,
                func.count().filter(Booking.state == "CONFIRMED").label("confirmed"),
                func.count().filter(occupied_predicate(now)).label("occupied"),
                func.count()
                .filter(and_(Booking.state == "CONFIRMED", Booking.user_id == (user.id if user else None)))
                .label("own"),
            )
            .where(Booking.event_id.in_(ids))
            .group_by(Booking.event_id)
        )

    async def managed_organization_ids(self, user):
        return await self._session.scalars(
            select(Membership.organization_id).where(
                Membership.user_id == user.id, Membership.role.in_(["OWNER", "MANAGER"])
            )
        )

    async def cover_assets(self, cover_ids):
        return await self._session.scalars(select(CoverAsset).where(CoverAsset.id.in_(cover_ids)))

    async def confirmed_seat_count(self, event):
        return await self._session.scalar(
            select(func.count())
            .select_from(Booking)
            .where(Booking.event_id == event.id, Booking.state == "CONFIRMED")
        )

    async def occupied_seat_count(self, event, now):
        return await self._session.scalar(
            select(func.count())
            .select_from(Booking)
            .where(Booking.event_id == event.id, occupied_predicate(now))
        )

    async def confirmed_booking_id(self, event, user):
        return await self._session.scalar(
            select(Booking.id).where(
                Booking.event_id == event.id, Booking.user_id == user.id, Booking.state == "CONFIRMED"
            )
        )

    async def event_venue(self, event):
        return await self._session.scalar(select(Venue).where(Venue.event_id == event.id))

    async def booking_payment(self, booking):
        return await self._session.scalar(select(Payment).where(Payment.booking_id == booking.id))

    async def check_in_id(self, booking):
        return await self._session.scalar(select(CheckIn.id).where(CheckIn.booking_id == booking.id))

    async def booking_payments(self, ids):
        return await self._session.scalars(select(Payment).where(Payment.booking_id.in_(ids)))

    async def checked_in_booking_ids(self, ids):
        return await self._session.scalars(select(CheckIn.booking_id).where(CheckIn.booking_id.in_(ids)))

    async def booking_events(self, bookings):
        return await self._session.scalars(
            select(Event).where(Event.id.in_({row.event_id for row in bookings}))
        )

    async def gift_enrollment(self, event, user_id):
        return await self._session.scalar(
            select(Enrollment).where(Enrollment.event_id == event.id, Enrollment.user_id == user_id)
        )

    async def affected_gift_assignments(self, enrollment, event):
        return await self._session.scalars(
            select(Assignment).where(
                Assignment.event_id == event.id,
                or_(Assignment.giver_id == enrollment.id, Assignment.recipient_id == enrollment.id),
            )
        )
