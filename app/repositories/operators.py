"""Persistence for explicit operator commands; never exposed as an HTTP API."""

from sqlalchemy import delete, func, select, update

from app.database.models import (
    AdminRecoveryCode,
    Assignment,
    Booking,
    CheckIn,
    Enrollment,
    Event,
    Invitation,
    Job,
    Membership,
    Notification,
    Organizer,
    Payment,
    Redemption,
    Refund,
    Session,
    User,
)
from app.repositories.base import BaseRepository


class OperatorRepository(BaseRepository):
    async def administrators(self):
        return (await self._session.execute(select(User.id, User.email).where(User.is_admin.is_(True)))).all()

    async def duplicate_realm_emails(self):
        return (
            await self._session.execute(
                select(User.is_admin, func.lower(User.email), func.count())
                .group_by(User.is_admin, func.lower(User.email))
                .having(func.count() > 1)
            )
        ).all()

    async def attached_user_counts(self, user_id):
        counts = {}
        for label, model, column in (
            ("events", Event, Event.owner_id),
            ("bookings", Booking, Booking.user_id),
            ("memberships", Membership, Membership.user_id),
            ("organizer_profiles", Organizer, Organizer.user_id),
        ):
            counts[label] = await self._session.scalar(
                select(func.count()).select_from(model).where(column == user_id)
            )
        return counts

    async def lock_administrator(self, email):
        return await self._session.scalar(
            select(User)
            .where(
                func.lower(User.email) == email.lower(),
                User.is_admin.is_(True),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def administrator_exists(self):
        return await self._session.scalar(select(User.id).where(User.is_admin.is_(True)))

    async def delete_recovery_codes(self, user_id):
        await self._session.execute(delete(AdminRecoveryCode).where(AdminRecoveryCode.user_id == user_id))

    async def revoke_sessions(self, user_id):
        await self._session.execute(update(Session).where(Session.user_id == user_id).values(revoked=True))

    async def seed_batch_exists(self, batch):
        return await self._session.scalar(select(User.id).where(User.seed_batch == batch))

    async def recovery_account(self, email):
        return await self._session.scalar(
            select(User).where(
                User.email == email.lower(),
                User.is_admin.is_(False),
            )
        )

    async def lock_demo_events(self, batch):
        return (
            await self._session.scalars(
                select(Event)
                .where(Event.seed_batch == batch)
                .order_by(Event.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).all()

    async def demo_has_external_activity(self, batch, event_ids):
        users = select(User.id).where(User.seed_batch == batch)
        foreign_booking = await self._session.scalar(
            select(Booking.id)
            .where(
                Booking.event_id.in_(event_ids),
                Booking.user_id.not_in(users),
            )
            .limit(1)
        )
        foreign_redemption = await self._session.scalar(
            select(Redemption.id)
            .where(
                Redemption.event_id.in_(event_ids),
                Redemption.user_id.not_in(users),
            )
            .limit(1)
        )
        return bool(foreign_booking or foreign_redemption)

    async def clear_demo_activity(self, batch, event_ids):
        from sqlalchemy import String

        users = select(User.id).where(User.seed_batch == batch)
        bookings = select(Booking.id).where(Booking.event_id.in_(event_ids))
        payments = select(Payment.id).where(Payment.booking_id.in_(bookings))
        invitations = select(Invitation.id).where(Invitation.event_id.in_(event_ids))
        await self._session.execute(delete(Assignment).where(Assignment.event_id.in_(event_ids)))
        await self._session.execute(delete(Enrollment).where(Enrollment.event_id.in_(event_ids)))
        await self._session.execute(delete(CheckIn).where(CheckIn.booking_id.in_(bookings)))
        await self._session.execute(delete(Refund).where(Refund.payment_id.in_(payments)))
        await self._session.execute(delete(Payment).where(Payment.booking_id.in_(bookings)))
        await self._session.execute(delete(Booking).where(Booking.event_id.in_(event_ids)))
        await self._session.execute(
            update(Session)
            .where(Session.pending_invitation_id.in_(invitations))
            .values(pending_invitation_id=None)
        )
        await self._session.execute(delete(Redemption).where(Redemption.event_id.in_(event_ids)))
        await self._session.execute(delete(Invitation).where(Invitation.event_id.in_(event_ids)))
        await self._session.execute(delete(Notification).where(Notification.user_id.in_(users)))
        user_strings = select(User.id.cast(String)).where(User.seed_batch == batch)
        await self._session.execute(delete(Job).where(Job.payload["user_id"].astext.in_(user_strings)))
