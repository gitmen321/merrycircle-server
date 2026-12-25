import asyncio
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select

from app.auth.passwords import digest
from app.database.models import Booking, CheckIn, Event, Job, Payment, Refund, Session, User
from app.main import app

pytestmark = pytest.mark.integration


def key():
    return {"Idempotency-Key": str(uuid4())}


async def simultaneous(operations):
    ready = asyncio.Event()

    async def one(operation):
        await ready.wait()
        return await operation()

    tasks = [asyncio.create_task(one(operation)) for operation in operations]
    ready.set()
    return await asyncio.gather(*tasks)


async def test_twelve_accounts_race_for_three_paid_holds(world):
    async with world["factory"]() as db, db.begin():
        event = await db.get(Event, world["event"].id)
        event.capacity, event.ticket_price_paise = 3, 10000
        users = [
            User(
                email=f"{uuid4()}@example.com",
                display_name="Race guest",
                password_hash=world["users"][1].password_hash,
            )
            for _ in range(12)
        ]
        db.add_all(users)
        await db.flush()
        clients = []
        for user in users:
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            db.add(
                Session(
                    user_id=user.id,
                    token_hash=digest(token),
                    csrf_token=csrf,
                    kind="web",
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                )
            )
            clients.append(
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://test",
                    cookies={"mc_web": token},
                    headers={"Origin": "http://localhost:5173", "X-CSRF-Token": csrf},
                )
            )
    path = f"/api/v1/events/{event.id}/bookings"
    try:
        responses = await simultaneous(
            [lambda client=client: client.post(path, headers=key()) for client in clients]
        )
        assert sum(response.status_code == 201 for response in responses) == 3
        assert all(response.status_code in {201, 409} for response in responses), [r.text for r in responses]
        async with world["factory"]() as db:
            held = await db.scalar(
                select(func.count())
                .select_from(Booking)
                .where(Booking.event_id == event.id, Booking.state == "HELD")
            )
            attempts = await db.scalar(
                select(func.count()).select_from(Payment).join(Booking).where(Booking.event_id == event.id)
            )
            assert held == attempts == 3
    finally:
        await asyncio.gather(*(client.aclose() for client in clients))


async def test_parallel_retry_returns_one_booking_and_one_notification_job(world):
    path = f"/api/v1/events/{world['event'].id}/bookings"
    headers = key()
    results = await simultaneous([lambda: world["a"].post(path, headers=headers) for _ in range(6)])
    assert all(result.status_code == 201 for result in results), [r.text for r in results]
    ids = {result.json()["id"] for result in results}
    assert len(ids) == 1
    async with world["factory"]() as db:
        bookings = await db.scalar(
            select(func.count()).select_from(Booking).where(Booking.event_id == world["event"].id)
        )
        jobs = await db.scalar(
            select(func.count()).select_from(Job).where(Job.dedupe_key == "confirmed:" + next(iter(ids)))
        )
        assert bookings == jobs == 1


async def test_parallel_checkout_and_cancellation_never_duplicate_payment_or_refund(world):
    async with world["factory"]() as db, db.begin():
        event = await db.get(Event, world["event"].id)
        event.ticket_price_paise = 10000
    reserved = await world["a"].post(f"/api/v1/events/{event.id}/bookings", headers=key())
    assert reserved.status_code == 201
    bid = reserved.json()["id"]
    prefix = f"/api/v1/bookings/{bid}"
    operations = [
        lambda: world["a"].post(prefix + "/simulated-checkout", json={"outcome": "SUCCESS"}, headers=key())
        for _ in range(4)
    ]
    operations += [lambda: world["a"].post(prefix + "/cancel", headers=key()) for _ in range(4)]
    results = await simultaneous(operations)
    assert all(result.status_code in {200, 409} for result in results), [r.text for r in results]
    async with world["factory"]() as db:
        booking = await db.get(Booking, UUID(bid))
        payments = (await db.scalars(select(Payment).where(Payment.booking_id == booking.id))).all()
        refunds = (await db.scalars(select(Refund).where(Refund.payment_id == payments[0].id))).all()
        assert len(payments) == 1 and len(refunds) <= 1
        assert booking.state == "CANCELLED"
        assert payments[0].status in {"FAILED", "REFUNDED"}
        assert (len(refunds) == 1) is (payments[0].status == "REFUNDED")
        if refunds:
            assert refunds[0].amount_paise == booking.total_paise


async def test_parallel_event_edits_allow_only_one_version(world):
    path = f"/api/v1/events/{world['event'].id}"
    results = await simultaneous(
        [
            lambda: world["host"].patch(
                path, json={"version": 1, "title": "Concurrent edit A"}, headers=key()
            ),
            lambda: world["host"].patch(
                path, json={"version": 1, "title": "Concurrent edit B"}, headers=key()
            ),
        ]
    )
    assert sorted(result.status_code for result in results) == [200, 409], [r.text for r in results]
    async with world["factory"]() as db:
        event = await db.get(Event, world["event"].id)
        assert event.version == 2
        assert event.title in {"Concurrent edit A", "Concurrent edit B"}


async def test_checkin_and_cancellation_cannot_both_succeed(world):
    response = await world["a"].post(f"/api/v1/events/{world['event'].id}/bookings", headers=key())
    bid = response.json()["id"]
    results = await simultaneous(
        [
            lambda: world["host"].post(
                f"/api/v1/bookings/{bid}/check-in",
                json={"override_reason": "Concurrency test"},
                headers=key(),
            ),
            lambda: world["a"].post(f"/api/v1/bookings/{bid}/cancel", headers=key()),
        ]
    )
    assert sorted(result.status_code for result in results) == [200, 409], [r.text for r in results]
    async with world["factory"]() as db:
        booking = await db.get(Booking, UUID(bid))
        checked = await db.scalar(select(CheckIn.id).where(CheckIn.booking_id == booking.id))
        assert (booking.state == "CONFIRMED" and checked is not None) or (
            booking.state == "CANCELLED" and checked is None
        )
