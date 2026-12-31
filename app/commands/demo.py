"""Narrow, explicit development reset. Refuse events touched by non-demo accounts."""

import re
from datetime import timedelta

from app.core.config import settings
from app.database.connection import session_factory
from app.repositories.operators import OperatorRepository


def valid_batch(batch):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", batch):
        raise ValueError("Use a batch name of 1–48 letters, numbers, underscores or hyphens")
    return batch


async def reset_batch(batch):
    valid_batch(batch)
    if settings().environment != "development":
        raise RuntimeError("Demo reset is development-only")
    async with session_factory()() as db, db.begin():
        repository = OperatorRepository(db)
        events = await repository.lock_demo_events(batch)
        if not events:
            raise RuntimeError("No such demo event batch. Nothing changed.")
        event_ids = [e.id for e in events]
        if await repository.demo_has_external_activity(batch, event_ids):
            raise RuntimeError("A non-demo account used this batch. Reset refused; preserve tester data.")
        await repository.clear_demo_activity(batch, event_ids)
        now = await repository.now()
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
