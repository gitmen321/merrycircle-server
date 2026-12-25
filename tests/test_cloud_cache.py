from unittest.mock import AsyncMock

import pytest

from app.core.redis_cache import public_cache
from app.database.models import Event

pytestmark = pytest.mark.integration


async def test_cached_discovery_revalidates_publication_and_returns_live_seats(world, monkeypatch):
    event_id = str(world["event"].id)
    metadata = {"page_size": 20, "total": None, "has_more": False, "next_cursor": None}
    monkeypatch.setattr(
        public_cache, "get", AsyncMock(return_value=({"ids": [event_id], "metadata": metadata}, "0"))
    )
    monkeypatch.setattr(public_cache, "put", AsyncMock())
    path = "/api/v1/events?pagination=cursor"
    before = await world["b"].get(path)
    assert before.status_code == 200
    assert before.json()["items"][0]["available_seats"] == 1
    assert "TOP SECRET ADDRESS" not in before.text
    booked = await world["a"].post(
        f"/api/v1/events/{event_id}/bookings", headers={"Idempotency-Key": "cache-test-booking-key"}
    )
    assert booked.status_code == 201
    after = await world["b"].get(path)
    assert after.json()["items"][0]["available_seats"] == 0
    async with world["factory"]() as db, db.begin():
        row = await db.get(Event, world["event"].id)
        row.status = "DRAFT"
    hidden = await world["b"].get(path)
    assert hidden.status_code == 200
    assert event_id not in [row["id"] for row in hidden.json()["items"]]


async def test_booking_succeeds_with_redis_down_and_postgres_counter_is_enforced(world, monkeypatch):
    from pydantic import SecretStr
    from sqlalchemy import select

    from app.auth.passwords import digest
    from app.core.config import settings
    from app.database.models import RateBucket

    monkeypatch.setattr(settings(), "redis_url", SecretStr("rediss://unused.invalid:6379"))
    monkeypatch.setattr(
        public_cache, "client", type("Broken", (), {"eval": AsyncMock(side_effect=ConnectionError)})()
    )
    monkeypatch.setattr(public_cache, "unavailable_until", 0.0)
    booked = await world["a"].post(
        f"/api/v1/events/{world['event'].id}/bookings", headers={"Idempotency-Key": "redis-outage-test-key"}
    )
    assert booked.status_code == 201, booked.text
    async with world["factory"]() as db:
        count = await db.scalar(
            select(RateBucket.count).where(RateBucket.key == digest(f"action:{world['users'][1].id}"))
        )
        assert count == 1
