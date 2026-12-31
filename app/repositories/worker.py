"""Job claiming, deduplication and bounded retention queries."""

from datetime import timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.database.models import (
    Assignment,
    Booking,
    Enrollment,
    Event,
    Idempotency,
    Job,
    Notification,
    RateBucket,
    RecoveryToken,
    Session,
)
from app.repositories.base import BaseRepository


class WorkerRepository(BaseRepository):
    async def claim_available(self, now):
        return await self._session.scalar(
            select(Job)
            .where(
                Job.available_at <= now,
                or_(Job.state == "PENDING", (Job.state == "RUNNING") & (Job.lease_until < now)),
            )
            .order_by(Job.available_at, Job.id)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
            .limit(1)
        )

    async def lock_lease(self, job_id, lease):
        return await self._session.scalar(
            select(Job)
            .where(
                Job.id == job_id,
                Job.state == "RUNNING",
                Job.lease_until == lease,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def insert_notification(self, *, user_id, kind, message, href, dedupe_key):
        await self._session.execute(
            insert(Notification)
            .values(
                user_id=user_id,
                kind=kind,
                message=message,
                href=href,
                dedupe_key=dedupe_key,
            )
            .on_conflict_do_nothing(index_elements=["dedupe_key"])
        )

    async def lock_maintenance_events(self):
        return (
            await self._session.scalars(
                select(Event)
                .where(Event.status == "PUBLISHED")
                .order_by(Event.id)
                .with_for_update(skip_locked=True)
                .execution_options(populate_existing=True)
                .limit(100)
            )
        ).all()

    async def confirmed_guests(self, event_id):
        return (
            await self._session.scalars(
                select(Booking.user_id).where(Booking.event_id == event_id, Booking.state == "CONFIRMED")
            )
        ).all()

    async def purge_expired(self, now):
        await self._session.execute(delete(Idempotency).where(Idempotency.expires_at < now))
        await self._session.execute(
            delete(Session).where(
                or_(
                    (Session.user_id.is_(None)) & (Session.expires_at < now),
                    Session.expires_at < now - timedelta(days=7),
                )
            )
        )
        await self._session.execute(
            delete(RecoveryToken).where(RecoveryToken.expires_at < now - timedelta(days=7))
        )
        await self._session.execute(
            delete(Notification).where(Notification.created_at < now - timedelta(days=30))
        )
        await self._session.execute(
            delete(Job).where(Job.state == "DONE", Job.created_at < now - timedelta(days=30))
        )
        await self._session.execute(
            delete(RateBucket).where(RateBucket.bucket < int(now.timestamp()) - 2 * 86400)
        )
        old_events = select(Event.id).where(Event.ends_at < now - timedelta(days=30))
        await self._session.execute(
            update(Assignment)
            .where(Assignment.event_id.in_(old_events))
            .values(recipient_snapshot={"display_name": "Details expired", "interests": [], "hint": ""})
        )
        await self._session.execute(
            update(Enrollment).where(Enrollment.event_id.in_(old_events)).values(interests=[], hint="")
        )
