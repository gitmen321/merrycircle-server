import asyncio
import json
import logging
import sys
import time
from datetime import timedelta
from uuid import UUID

from app.core.config import settings
from app.database.connection import session_factory
from app.database.models import (
    Job,
    User,
)
from app.repositories.worker import WorkerRepository
from app.services.shared import expire_holds, invalidate_holds, notify

logger = logging.getLogger("merrycircle")


async def tick():
    factory = session_factory()
    async with factory() as db, db.begin():
        repository = WorkerRepository(db)
        now = await repository.now()
        job = await repository.claim_available(now)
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
                repository = WorkerRepository(db)
                job = await repository.lock_lease(job_id, lease)
                if not job:
                    return
                if job.kind != "NOTIFICATION":
                    raise ValueError("UNKNOWN_JOB_KIND")
                payload = job.payload
                await repository.insert_notification(
                    user_id=UUID(payload["user_id"]),
                    kind=payload["kind"],
                    message=payload["message"],
                    href=payload["href"],
                    dedupe_key=job.dedupe_key,
                )
                job.state, job.lease_until = "DONE", None
        except Exception as exc:
            async with factory() as db, db.begin():
                repository = WorkerRepository(db)
                job = await repository.get(Job, job_id, with_for_update=True)
                if job and job.lease_until == lease:
                    job.state = "FAILED" if job.attempts >= 5 else "PENDING"
                    job.last_error = type(exc).__name__
                    job.available_at = await repository.now() + timedelta(seconds=min(300, 2**job.attempts))
                    job.lease_until = None
                    logger.warning(
                        json.dumps({"code": "WORKER_RETRY", "job_id": str(job.id), "attempt": job.attempts})
                    )
    return bool(job_id)


async def maintenance():
    async with session_factory()() as db, db.begin():
        repository = WorkerRepository(db)
        now = await repository.now()
        events = await repository.lock_maintenance_events()
        for event in events:
            await expire_holds(repository, event.id, now)
            owner = await repository.get(User, event.owner_id)
            if event.suspended or owner.suspended:
                await invalidate_holds(repository, event)
                users = await repository.confirmed_guests(event.id)
                for uid in users:
                    await notify(
                        repository,
                        uid,
                        "ACCESS_CHANGED",
                        f"/events/{event.id}",
                        f"access:{event.id}:{event.version}:{uid}",
                    )
            if event.ends_at <= now:
                event.status = "COMPLETED"
        await repository.purge_expired(now)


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
