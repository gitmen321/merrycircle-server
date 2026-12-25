import asyncio
import json
import logging
import sys
import time
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from app.database.connection import clock, session_factory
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
    User,
)
from app.services.shared import expire_holds, invalidate_holds, notify

logger = logging.getLogger("merrycircle")


async def tick():
    factory = session_factory()
    async with factory() as db, db.begin():
        now = await clock(db)
        job = await db.scalar(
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
        if job:
            job.state, job.lease_until, job.attempts = (
                "RUNNING",
                now + timedelta(seconds=60),
                job.attempts + 1,
            )
            job_id, lease = job.id, job.lease_until
        else:
            job_id = None
    if job_id:
        try:
            async with factory() as db, db.begin():
                job = await db.scalar(
                    select(Job)
                    .where(Job.id == job_id, Job.state == "RUNNING", Job.lease_until == lease)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
                if not job:
                    return
                if job.kind != "NOTIFICATION":
                    raise ValueError("UNKNOWN_JOB_KIND")
                payload = job.payload
                await db.execute(
                    insert(Notification)
                    .values(
                        user_id=UUID(payload["user_id"]),
                        kind=payload["kind"],
                        message=payload["message"],
                        href=payload["href"],
                        dedupe_key=job.dedupe_key,
                    )
                    .on_conflict_do_nothing(index_elements=["dedupe_key"])
                )
                job.state, job.lease_until = "DONE", None
        except Exception as exc:
            async with factory() as db, db.begin():
                job = await db.get(Job, job_id, with_for_update=True)
                if job and job.lease_until == lease:
                    job.state = "FAILED" if job.attempts >= 5 else "PENDING"
                    job.last_error = type(exc).__name__
                    job.available_at = await clock(db) + timedelta(seconds=min(300, 2**job.attempts))
                    job.lease_until = None
                    logger.warning(
                        json.dumps({"code": "WORKER_RETRY", "job_id": str(job.id), "attempt": job.attempts})
                    )
    return bool(job_id)


async def maintenance():
    async with session_factory()() as db, db.begin():
        now = await clock(db)
        events = (
            await db.scalars(
                select(Event)
                .where(Event.status == "PUBLISHED")
                .order_by(Event.id)
                .with_for_update(skip_locked=True)
                .execution_options(populate_existing=True)
                .limit(100)
            )
        ).all()
        for event in events:
            await expire_holds(db, event.id, now)
            owner = await db.get(User, event.owner_id)
            if event.suspended or owner.suspended:
                await invalidate_holds(db, event)
                users = (
                    await db.scalars(
                        select(Booking.user_id).where(
                            Booking.event_id == event.id, Booking.state == "CONFIRMED"
                        )
                    )
                ).all()
                for uid in users:
                    await notify(
                        db,
                        uid,
                        "ACCESS_CHANGED",
                        f"/events/{event.id}",
                        f"access:{event.id}:{event.version}:{uid}",
                    )
            if event.ends_at <= now:
                event.status = "COMPLETED"
        await db.execute(delete(Idempotency).where(Idempotency.expires_at < now))
        await db.execute(
            delete(Session).where(
                or_(
                    (Session.user_id.is_(None)) & (Session.expires_at < now),
                    Session.expires_at < now - timedelta(days=7),
                )
            )
        )
        await db.execute(delete(RecoveryToken).where(RecoveryToken.expires_at < now - timedelta(days=7)))
        await db.execute(delete(Notification).where(Notification.created_at < now - timedelta(days=30)))
        await db.execute(delete(Job).where(Job.state == "DONE", Job.created_at < now - timedelta(days=30)))
        await db.execute(delete(RateBucket).where(RateBucket.bucket < int(now.timestamp()) - 2 * 86400))
        old_events = select(Event.id).where(Event.ends_at < now - timedelta(days=30))
        await db.execute(
            update(Assignment)
            .where(Assignment.event_id.in_(old_events))
            .values(recipient_snapshot={"display_name": "Details expired", "interests": [], "hint": ""})
        )
        await db.execute(
            update(Enrollment).where(Enrollment.event_id.in_(old_events)).values(interests=[], hint="")
        )


async def run():
    from app.core.observability import configure

    configure("worker.log")

    next_maintenance = 0.0
    while True:
        processed = False
        try:
            processed = await tick()
            if time.monotonic() >= next_maintenance:
                await maintenance()
                next_maintenance = time.monotonic() + 30
        except Exception as exc:
            logger.error(json.dumps({"code": "WORKER_UNAVAILABLE", "error_type": type(exc).__name__}))
        await asyncio.sleep(0 if processed else settings().worker_poll_seconds)


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run())
