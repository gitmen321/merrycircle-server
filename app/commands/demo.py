"""Narrow, explicit development reset. Refuse events touched by non-demo accounts."""

import re
from datetime import timedelta

from sqlalchemy import String, delete, select, update

from app.core.config import settings
from app.database.connection import clock, session_factory
from app.database.models import (
    Assignment,
    Booking,
    CheckIn,
    Enrollment,
    Event,
    Invitation,
    Job,
    Notification,
    Payment,
    Redemption,
    Refund,
    Session,
    User,
)


def valid_batch(batch):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", batch):
        raise ValueError("Use a batch name of 1–48 letters, numbers, underscores or hyphens")
    return batch


async def reset_batch(batch):
    valid_batch(batch)
    if settings().environment != "development":
        raise RuntimeError("Demo reset is development-only")
    async with session_factory()() as db, db.begin():
        users = select(User.id).where(User.seed_batch == batch)
        events = (
            await db.scalars(
                select(Event)
                .where(Event.seed_batch == batch)
                .order_by(Event.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).all()
        if not events:
            raise RuntimeError("No such demo event batch. Nothing changed.")
        event_ids = [e.id for e in events]
        foreign = await db.scalar(
            select(Booking.id).where(Booking.event_id.in_(event_ids), Booking.user_id.not_in(users)).limit(1)
        )
        foreign_invite = await db.scalar(
            select(Redemption.id)
            .where(Redemption.event_id.in_(event_ids), Redemption.user_id.not_in(users))
            .limit(1)
        )
        if foreign or foreign_invite:
            raise RuntimeError("A non-demo account used this batch. Reset refused; preserve tester data.")
        bookings = select(Booking.id).where(Booking.event_id.in_(event_ids))
        payments = select(Payment.id).where(Payment.booking_id.in_(bookings))
        invitations = select(Invitation.id).where(Invitation.event_id.in_(event_ids))
        await db.execute(delete(Assignment).where(Assignment.event_id.in_(event_ids)))
        await db.execute(delete(Enrollment).where(Enrollment.event_id.in_(event_ids)))
        await db.execute(delete(CheckIn).where(CheckIn.booking_id.in_(bookings)))
        await db.execute(delete(Refund).where(Refund.payment_id.in_(payments)))
        await db.execute(delete(Payment).where(Payment.booking_id.in_(bookings)))
        await db.execute(delete(Booking).where(Booking.event_id.in_(event_ids)))
        await db.execute(
            update(Session)
            .where(Session.pending_invitation_id.in_(invitations))
            .values(pending_invitation_id=None)
        )
        await db.execute(delete(Redemption).where(Redemption.event_id.in_(event_ids)))
        await db.execute(delete(Invitation).where(Invitation.event_id.in_(event_ids)))
        await db.execute(delete(Notification).where(Notification.user_id.in_(users)))
        user_strings = select(User.id.cast(String)).where(User.seed_batch == batch)
        await db.execute(delete(Job).where(Job.payload["user_id"].astext.in_(user_strings)))
        now = await clock(db)
        for index, event in enumerate(events):
            event.status = "PUBLISHED"
            event.suspended = False
            event.drawn_at = None
            event.cancellation_reason = None
            event.starts_at = now + timedelta(days=7 + index)
            event.ends_at = event.starts_at + timedelta(hours=3)
            event.booking_deadline = event.starts_at - timedelta(hours=1)
            event.cancellation_deadline = event.starts_at
            event.gift_opt_in_deadline = now + timedelta(hours=1)
            event.planned_draw_time = now + timedelta(hours=1)
            event.version += 1
    print(
        f"Reset {len(events)} synthetic events in batch {batch}; preserved accounts, configuration, and audit."
    )
    return len(events)
