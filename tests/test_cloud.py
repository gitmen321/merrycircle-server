import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.auth.passwords import digest
from app.database.models import Assignment, Booking, Event, Invitation, Payment, Refund

pytestmark = pytest.mark.integration


def key():
    return {"Idempotency-Key": str(uuid4())}


async def configure(world, **values):
    async with world["factory"]() as db, db.begin():
        row = await db.get(Event, world["event"].id)
        for k, v in values.items():
            setattr(row, k, v)


async def test_last_seat_and_private_location(world):
    path = f"/api/v1/events/{world['event'].id}"
    before = await world["a"].get(path)
    assert before.status_code == 200, before.text
    assert "TOP SECRET ADDRESS" not in before.text and "private-map" not in before.text
    a, b = await asyncio.gather(
        world["a"].post(path + "/bookings", headers=key()), world["b"].post(path + "/bookings", headers=key())
    )
    assert sorted([a.status_code, b.status_code]) == [201, 409], (a.text, b.text)
    winner = world["a"] if a.status_code == 201 else world["b"]
    detail = await winner.get(path)
    assert detail.json()["venue"]["address"] == "TOP SECRET ADDRESS"


async def test_concurrent_same_key_and_lost_response(world):
    path = f"/api/v1/events/{world['event'].id}/bookings"
    headers = key()
    a, b = await asyncio.gather(
        world["a"].post(path, headers=headers), world["a"].post(path, headers=headers)
    )
    assert a.status_code == b.status_code == 201, (a.text, b.text)
    assert a.json()["id"] == b.json()["id"]
    again = await world["a"].post(path, headers=headers)
    assert again.json()["id"] == a.json()["id"]


async def test_cancellation_refund_once_and_rebooking(world):
    await configure(world, ticket_price_paise=10000)
    booking = await world["a"].post(f"/api/v1/events/{world['event'].id}/bookings", headers=key())
    assert booking.status_code == 201, booking.text
    bid = booking.json()["id"]
    paid = await world["a"].post(
        f"/api/v1/bookings/{bid}/simulated-checkout", json={"outcome": "SUCCESS"}, headers=key()
    )
    assert paid.status_code == 200, paid.text
    first = await world["a"].post(f"/api/v1/bookings/{bid}/cancel", headers=key())
    second = await world["a"].post(f"/api/v1/bookings/{bid}/cancel", headers=key())
    assert first.status_code == second.status_code == 200
    async with world["factory"]() as db:
        payment = await db.scalar(select(Payment).where(Payment.booking_id == UUID(bid)))
        assert (
            await db.scalar(select(func.count()).select_from(Refund).where(Refund.payment_id == payment.id))
            == 1
        )
    again = await world["a"].post(f"/api/v1/events/{world['event'].id}/bookings", headers=key())
    assert again.status_code == 201 and again.json()["id"] != bid


async def test_expired_hold_and_quote_snapshot(world):
    await configure(world, ticket_price_paise=10000)
    result = await world["a"].post(f"/api/v1/events/{world['event'].id}/bookings", headers=key())
    bid = UUID(result.json()["id"])
    await configure(world, ticket_price_paise=30000)
    async with world["factory"]() as db, db.begin():
        row = await db.get(Booking, bid)
        assert row.total_paise == 10000
        row.hold_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    expired = await world["a"].post(
        f"/api/v1/bookings/{bid}/simulated-checkout", json={"outcome": "SUCCESS"}, headers=key()
    )
    assert expired.status_code == 409 and expired.json()["error"]["code"] == "HOLD_EXPIRED"
    new = await world["b"].post(f"/api/v1/events/{world['event'].id}/bookings", headers=key())
    assert new.status_code == 201 and new.json()["total_paise"] == 30000


async def test_idempotency_payload_conflict_and_denied_ownership(world):
    await configure(world, ticket_price_paise=10000)
    booking = (await world["a"].post(f"/api/v1/events/{world['event'].id}/bookings", headers=key())).json()
    bid = booking["id"]
    headers = key()
    ok = await world["a"].post(
        f"/api/v1/bookings/{bid}/simulated-checkout", json={"outcome": "SUCCESS"}, headers=headers
    )
    assert ok.status_code == 200, ok.text
    conflict = await world["a"].post(
        f"/api/v1/bookings/{bid}/simulated-checkout", json={"outcome": "FAILURE"}, headers=headers
    )
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert (await world["b"].get(f"/api/v1/bookings/{bid}")).status_code == 404
    assert (await world["a"].get("/api/v1/admin/statistics")).status_code in [401, 403]


async def test_gift_draw_immutable_private_and_withdrawal(world):
    now = datetime.now(UTC)
    await configure(
        world,
        capacity=2,
        gift_enabled=True,
        gift_opt_in_deadline=now + timedelta(hours=1),
        planned_draw_time=now + timedelta(hours=1),
    )
    path = f"/api/v1/events/{world['event'].id}"
    for who in ["a", "b"]:
        assert (await world[who].post(path + "/bookings", headers=key())).status_code == 201
        enrolled = await world[who].put(
            path + "/gift-enrollment", json={"interests": ["Books"], "hint": "Private gift hint"}
        )
        assert enrolled.status_code == 200, enrolled.text
    await configure(
        world, gift_opt_in_deadline=now - timedelta(minutes=2), planned_draw_time=now - timedelta(minutes=1)
    )
    a, b = await asyncio.gather(
        world["host"].post(path + "/gift-draw", headers=key()),
        world["host"].post(path + "/gift-draw", headers=key()),
    )
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    assert a.json()["count"] == b.json()["count"] == 2
    for who in ["a", "b"]:
        recipient = await world[who].get(path + "/my-recipient")
        assert recipient.status_code == 200 and recipient.headers["cache-control"] == "private, no-store"
        assert "giver_id" not in recipient.text and "recipient_id" not in recipient.text
    assert (await world["host"].get(path + "/my-recipient")).status_code == 404
    before = (await world["a"].get(path + "/my-recipient")).json()["display_name"]
    assert (await world["b"].post(path + "/gift-withdrawal", headers=key())).status_code == 200
    after = (await world["a"].get(path + "/my-recipient")).json()
    assert after["display_name"] == before and after["recipient_withdrawn"]
    async with world["factory"]() as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(Assignment).where(Assignment.event_id == world["event"].id)
            )
            == 2
        )


async def test_invitation_atomic_binding_and_retry(world):
    await configure(world, visibility="INVITE_ONLY")
    token = "a-secure-invitation-token-" + str(uuid4())
    async with world["factory"]() as db, db.begin():
        db.add(
            Invitation(
                event_id=world["event"].id,
                token_hash=digest(token),
                expires_at=datetime.now(UTC) + timedelta(days=1),
            )
        )
    for who in ["a", "b"]:
        assert (
            await world[who].post("/api/v1/invitations/context", json={"token": token})
        ).status_code == 200
    a, b = await asyncio.gather(
        world["a"].post("/api/v1/invitations/redeem", headers=key()),
        world["b"].post("/api/v1/invitations/redeem", headers=key()),
    )
    assert sorted([a.status_code, b.status_code]) == [200, 404], (a.text, b.text)
    winner = world["a"] if a.status_code == 200 else world["b"]
    assert (await winner.post("/api/v1/invitations/redeem", headers=key())).status_code == 200


async def test_csrf_and_checkin_idempotency(world):
    path = f"/api/v1/events/{world['event'].id}/bookings"
    denied = await world["a"].post(path, headers={**key(), "X-CSRF-Token": "incorrect"})
    assert denied.status_code == 403
    booking = (await world["a"].post(path, headers=key())).json()
    bid = booking["id"]
    outside = await world["host"].post(f"/api/v1/bookings/{bid}/check-in", json={}, headers=key())
    assert outside.status_code == 422
    checked = await world["host"].post(
        f"/api/v1/bookings/{bid}/check-in", json={"override_reason": "Pilot check-in test"}, headers=key()
    )
    assert checked.status_code == 200, checked.text
    again = await world["host"].post(
        f"/api/v1/bookings/{bid}/check-in", json={"override_reason": "Pilot check-in test"}, headers=key()
    )
    assert again.status_code == 200 and again.json()["already_completed"]


async def test_event_cancellation_racing_with_checkout(world):
    await configure(world, ticket_price_paise=10000)
    path = f"/api/v1/events/{world['event'].id}"
    booking = (await world["a"].post(path + "/bookings", headers=key())).json()
    payment, cancellation = await asyncio.gather(
        world["a"].post(
            f"/api/v1/bookings/{booking['id']}/simulated-checkout", json={"outcome": "SUCCESS"}, headers=key()
        ),
        world["host"].post(path + "/cancel", json={"reason": "Test cancellation"}, headers=key()),
    )
    assert cancellation.status_code == 200, cancellation.text
    assert payment.status_code in (200, 409), payment.text
    async with world["factory"]() as db:
        row = await db.get(Booking, UUID(booking["id"]))
        assert row.state == "CANCELLED"
        paid = await db.scalar(select(Payment).where(Payment.booking_id == row.id))
        assert paid.status in ("FAILED", "REFUNDED")


async def test_capacity_reduction_races_with_bookings(world):
    await configure(world, capacity=2)
    path = f"/api/v1/events/{world['event'].id}"
    results = await asyncio.gather(
        world["a"].post(path + "/bookings", headers=key()),
        world["b"].post(path + "/bookings", headers=key()),
        world["host"].patch(path, json={"version": 1, "capacity": 1}, headers=key()),
    )
    assert all(r.status_code in (200, 201, 409) for r in results), [r.text for r in results]
    async with world["factory"]() as db:
        event = await db.get(Event, world["event"].id)
        count = await db.scalar(
            select(func.count())
            .select_from(Booking)
            .where(Booking.event_id == event.id, Booking.state == "CONFIRMED")
        )
        assert count <= event.capacity


async def test_organization_boundaries_and_last_owner(world):
    response = await world["host"].post(
        "/api/v1/organizations", json={"name": "Test organization"}, headers=key()
    )
    assert response.status_code == 201, response.text
    org = response.json()
    owner = org["members"][0]["id"]
    denied = await world["a"].get(f"/api/v1/organizations/{org['id']}")
    assert denied.status_code == 404
    last = await world["host"].patch(
        f"/api/v1/organizations/{org['id']}/members/{owner}", json={"role": "MEMBER"}, headers=key()
    )
    assert last.status_code == 409 and last.json()["error"]["code"] == "LAST_OWNER"
    member = await world["host"].post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": world["users"][1].email, "role": "MANAGER"},
        headers=key(),
    )
    assert member.status_code == 201, member.text


async def test_duplicate_worker_and_interrupted_lease(world, monkeypatch):
    from app.database.models import Job, Notification
    from app.jobs import worker

    monkeypatch.setattr(worker, "session_factory", lambda: world["factory"])
    dedupe = f"test-notice:{uuid4()}"
    async with world["factory"]() as db, db.begin():
        job = Job(
            dedupe_key=dedupe,
            kind="NOTIFICATION",
            state="RUNNING",
            attempts=1,
            available_at=datetime.now(UTC) - timedelta(days=1),
            lease_until=datetime.now(UTC) - timedelta(minutes=1),
            payload={
                "user_id": str(world["users"][1].id),
                "kind": "GIFT_AVAILABLE",
                "message": "Your exchange is ready.",
                "href": "/bookings",
            },
        )
        db.add(job)
    await asyncio.gather(worker.tick(), worker.tick())
    async with world["factory"]() as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(Notification).where(Notification.dedupe_key == dedupe)
            )
            == 1
        )


async def test_review_requires_admin_and_is_audited(world):
    from app.database.models import Audit, Organizer, Review

    async with world["factory"]() as db, db.begin():
        profile = await db.scalar(select(Organizer).where(Organizer.user_id == world["users"][0].id))
        profile.review_status = "PENDING"
        row = Review(organizer_id=profile.id, snapshot={"display_name": "Test host"}, state="PENDING")
        db.add(row)
        await db.flush()
        rid = row.id
    path = f"/api/v1/admin/reviews/{rid}/decision"
    assert (
        await world["a"].post(path, json={"decision": "VERIFIED", "reason": "Pilot review"}, headers=key())
    ).status_code in (401, 403)
    response = await world["admin"].post(
        path, json={"decision": "VERIFIED", "reason": "Pilot review"}, headers=key()
    )
    assert response.status_code == 200, response.text
    async with world["factory"]() as db:
        assert await db.scalar(select(Audit.id).where(Audit.target_id == rid)) is not None


async def test_draft_retries_and_version_conflicts(world):
    headers = key()
    a = await world["host"].post("/api/v1/events", json={"theme": "coffee"}, headers=headers)
    b = await world["host"].post("/api/v1/events", json={"theme": "coffee"}, headers=headers)
    assert a.status_code == b.status_code == 201, (a.text, b.text)
    assert a.json()["id"] == b.json()["id"]
    path = "/api/v1/events/" + a.json()["id"]
    change = key()
    payload = {"version": 1, "title": "A persistent draft"}
    first = await world["host"].patch(path, json=payload, headers=change)
    replay = await world["host"].patch(path, json=payload, headers=change)
    assert first.status_code == replay.status_code == 200, (first.text, replay.text)
    assert first.json()["version"] == replay.json()["version"] == 2
    denied = await world["b"].get(path)
    assert denied.status_code == 404


async def test_invitation_creation_retry_stores_only_hash(world, monkeypatch):
    import secrets

    from app.core.config import settings

    monkeypatch.setattr(settings(), "secret_key", secrets.token_urlsafe(48))
    path = f"/api/v1/events/{world['event'].id}/invitations"
    headers = key()
    first = await world["host"].post(path, json={}, headers=headers)
    replay = await world["host"].post(path, json={}, headers=headers)
    assert first.status_code == replay.status_code == 201, (first.text, replay.text)
    assert first.json()["token"] == replay.json()["token"]
    async with world["factory"]() as db:
        row = await db.get(Invitation, UUID(first.json()["id"]))
        assert row.token_hash == digest(first.json()["token"])
        assert row.token_hash != first.json()["token"]


async def test_event_metrics_exclude_platform_counts_and_dates_filter_admin(world):
    own = await world["host"].get(f"/api/v1/events/{world['event'].id}/statistics")
    assert own.status_code == 200, own.text
    assert "registered_users" not in own.json() and "pending_reviews" not in own.json()
    date = (datetime.now(UTC) + timedelta(days=30)).isoformat()
    filtered = await world["admin"].get("/api/v1/admin/statistics", params={"date_from": date})
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["registered_users"] == 0
    assert filtered.json()["booking_attempts"] == 0


async def test_suspension_invalidates_hold_before_worker_and_restore(world):
    await configure(world, ticket_price_paise=10000)
    event_id = world["event"].id
    booking = (await world["a"].post(f"/api/v1/events/{event_id}/bookings", headers=key())).json()
    for action in ["suspend", "restore"]:
        response = await world["admin"].post(
            f"/api/v1/admin/events/{event_id}/{action}",
            json={"reason": "Pilot moderation test"},
            headers=key(),
        )
        assert response.status_code == 200, response.text
    checkout = await world["a"].post(
        f"/api/v1/bookings/{booking['id']}/simulated-checkout", json={"outcome": "SUCCESS"}, headers=key()
    )
    assert checkout.status_code == 409
    async with world["factory"]() as db:
        row = await db.get(Booking, UUID(booking["id"]))
        assert row.state == "CANCELLED"


async def test_many_accounts_compete_for_limited_seats(world):
    import secrets

    import httpx

    from app.database.models import Session, User
    from app.main import app

    await configure(world, capacity=3)
    clients = []
    async with world["factory"]() as db, db.begin():
        users = [
            User(
                email=f"{uuid4().hex}@example.com",
                display_name=f"Contender {i}",
                password_hash=world["users"][1].password_hash,
            )
            for i in range(8)
        ]
        db.add_all(users)
        await db.flush()
        for user in users:
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            db.add(
                Session(
                    user_id=user.id,
                    token_hash=digest(token),
                    csrf_token=csrf,
                    kind="web",
                    expires_at=datetime.now(UTC) + timedelta(hours=2),
                )
            )
            clients.append(
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://test",
                    headers={"Origin": "http://localhost:5173", "X-CSRF-Token": csrf},
                    cookies={"mc_web": token},
                )
            )
    try:
        results = await asyncio.gather(
            *(c.post(f"/api/v1/events/{world['event'].id}/bookings", headers=key()) for c in clients)
        )
        assert sum(r.status_code == 201 for r in results) == 3, [r.text for r in results]
        assert all(r.status_code in (201, 409) for r in results)
    finally:
        for client in clients:
            await client.aclose()


async def test_booking_cancellation_races_with_gift_draw(world):
    now = datetime.now(UTC)
    await configure(
        world,
        capacity=2,
        gift_enabled=True,
        gift_opt_in_deadline=now + timedelta(hours=1),
        planned_draw_time=now + timedelta(hours=1),
    )
    path = f"/api/v1/events/{world['event'].id}"
    bookings = []
    for who in ["a", "b"]:
        bookings.append((await world[who].post(path + "/bookings", headers=key())).json())
        assert (
            await world[who].put(path + "/gift-enrollment", json={"interests": ["Books"]})
        ).status_code == 200
    await configure(
        world, gift_opt_in_deadline=now - timedelta(minutes=2), planned_draw_time=now - timedelta(minutes=1)
    )
    drawn, cancelled = await asyncio.gather(
        world["host"].post(path + "/gift-draw", headers=key()),
        world["b"].post(f"/api/v1/bookings/{bookings[1]['id']}/cancel", headers=key()),
    )
    assert drawn.status_code in (200, 409), drawn.text
    assert cancelled.status_code == 200, cancelled.text
    async with world["factory"]() as db:
        count = await db.scalar(
            select(func.count()).select_from(Assignment).where(Assignment.event_id == world["event"].id)
        )
        assert count in (0, 2)
        from app.database.models import Enrollment

        enrollment = await db.scalar(
            select(Enrollment).where(
                Enrollment.event_id == world["event"].id, Enrollment.user_id == world["users"][2].id
            )
        )
        assert enrollment.withdrawn


async def test_manual_recovery_revokes_sessions_and_is_single_use(world):
    from app.database.models import RecoveryToken

    token = "private-recovery-token-" + str(uuid4())
    async with world["factory"]() as db, db.begin():
        db.add(
            RecoveryToken(
                user_id=world["users"][1].id,
                token_hash=digest(token),
                expires_at=datetime.now(UTC) + timedelta(minutes=15),
            )
        )
    password = "a-new-private-test-password"
    response = await world["a"].post(
        "/api/v1/auth/recovery/complete", json={"token": token, "password": password}
    )
    assert response.status_code == 200, response.text
    assert (await world["a"].get("/api/v1/me")).status_code == 401
    world["a"].cookies.clear()
    session = (await world["a"].get("/api/v1/auth/session")).json()
    world["a"].headers["X-CSRF-Token"] = session["csrf_token"]
    replay = await world["a"].post(
        "/api/v1/auth/recovery/complete", json={"token": token, "password": password}
    )
    assert replay.status_code == 422 and replay.json()["error"]["code"] == "RECOVERY_INVALID"
    signed = await world["a"].post(
        "/api/v1/auth/login", json={"email": world["users"][1].email, "password": password}
    )
    assert signed.status_code == 200, signed.text
