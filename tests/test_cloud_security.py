from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select

from app.auth.passwords import digest
from app.database.models import Event, Membership, Notification, Organization, Session, User
from app.main import app

pytestmark = pytest.mark.integration


def key():
    return {"Idempotency-Key": str(uuid4())}


async def test_anonymous_private_reads_are_denied_but_public_browsing_works(world):
    eid = world["event"].id
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for path in [
            "/me",
            "/me/organizer-profile",
            "/host/events",
            "/organizations",
            "/me/bookings",
            "/notifications",
            f"/events/{eid}/gift-status",
            f"/events/{eid}/my-recipient",
            f"/events/{eid}/attendees",
            f"/events/{eid}/statistics",
            f"/events/{eid}/invitations",
            "/admin/statistics",
            "/admin/events",
        ]:
            response = await client.get("/api/v1" + path)
            assert response.status_code == 401, (path, response.text)
        public = await client.get(f"/api/v1/events/{eid}")
        assert public.status_code == 200
        assert "TOP SECRET ADDRESS" not in public.text
        assert "Secret House" not in public.text


async def test_cross_account_event_booking_and_invitation_mutations_are_denied(world):
    eid = world["event"].id
    prefix = f"/api/v1/events/{eid}"
    booking = await world["a"].post(prefix + "/bookings", headers=key())
    assert booking.status_code == 201, booking.text
    bid = booking.json()["id"]
    invitation = await world["host"].post(prefix + "/invitations", json={}, headers=key())
    assert invitation.status_code == 201, invitation.text
    actions = [
        ("get", f"/api/v1/bookings/{bid}", None),
        ("post", f"/api/v1/bookings/{bid}/cancel", None),
        ("post", f"/api/v1/bookings/{bid}/simulated-checkout", {"outcome": "SUCCESS"}),
        ("post", f"/api/v1/bookings/{bid}/check-in", {}),
        ("patch", prefix, {"version": 1, "title": "Unauthorized title"}),
        ("post", prefix + "/publish", None),
        ("post", prefix + "/cancel", {"reason": "Unauthorized cancellation"}),
        ("get", prefix + "/attendees", None),
        ("get", prefix + "/statistics", None),
        ("get", prefix + "/invitations", None),
        ("post", prefix + "/invitations", {}),
        ("post", prefix + "/gift-draw", None),
        ("delete", f"/api/v1/invitations/{invitation.json()['id']}", None),
    ]
    for method, path, payload in actions:
        response = await world["b"].request(method, path, json=payload, headers=key())
        assert response.status_code == 404, (path, response.text)


async def test_organization_manager_member_and_nested_member_boundaries(world):
    org_a = Organization(name="Security A", creator_id=world["users"][0].id)
    org_b = Organization(name="Security B", creator_id=world["users"][0].id)
    async with world["factory"]() as db, db.begin():
        db.add_all([org_a, org_b])
        await db.flush()
        foreign = Membership(organization_id=org_b.id, user_id=world["users"][2].id, role="MEMBER")
        db.add_all(
            [
                Membership(organization_id=org_a.id, user_id=world["users"][0].id, role="OWNER"),
                Membership(organization_id=org_a.id, user_id=world["users"][1].id, role="MANAGER"),
                Membership(organization_id=org_a.id, user_id=world["users"][2].id, role="MEMBER"),
                Membership(organization_id=org_b.id, user_id=world["users"][0].id, role="OWNER"),
                foreign,
            ]
        )
        event = await db.get(Event, world["event"].id)
        event.organization_id = org_a.id
        await db.flush()
    path = f"/api/v1/events/{world['event'].id}/attendees"
    assert (await world["a"].get(path)).status_code == 200
    assert (await world["b"].get(path)).status_code == 404
    assert (await world["b"].get(f"/api/v1/organizations/{org_a.id}")).status_code == 200
    denied = await world["a"].patch(f"/api/v1/organizations/{org_a.id}", json={"name": "No permission"})
    assert denied.status_code == 404
    nested = f"/api/v1/organizations/{org_a.id}/members/{foreign.id}"
    assert (await world["host"].patch(nested, json={"role": "MANAGER"}, headers=key())).status_code == 404
    assert (await world["host"].delete(nested)).status_code == 404


async def test_notifications_are_owned_and_admin_header_is_not_a_role(world):
    async with world["factory"]() as db, db.begin():
        notice = Notification(
            user_id=world["users"][1].id,
            kind="TEST",
            message="Private notification",
            href="/bookings",
            dedupe_key=str(uuid4()),
        )
        db.add(notice)
        await db.flush()
    assert (
        await world["a"].patch(f"/api/v1/notifications/{notice.id}", json={"read": True})
    ).status_code == 200
    assert (
        await world["b"].patch(f"/api/v1/notifications/{notice.id}", json={"read": True})
    ).status_code == 404
    listed = await world["b"].get("/api/v1/notifications")
    assert "Private notification" not in listed.text
    forged = await world["a"].get("/api/v1/admin/events", headers={"X-MerryCircle-App": "admin"})
    assert forged.status_code in (401, 403)


async def test_admin_cookie_without_admin_privilege_is_denied(world):
    token, csrf = str(uuid4()), str(uuid4())
    async with world["factory"]() as db, db.begin():
        db.add(
            Session(
                user_id=world["users"][1].id,
                token_hash=digest(token),
                csrf_token=csrf,
                kind="admin",
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        cookies={"mc_admin": token},
        headers={"Origin": "http://localhost:5174", "X-CSRF-Token": csrf},
    ) as client:
        for method, path, payload in [
            ("GET", "/admin/statistics", None),
            ("GET", "/admin/events", None),
            ("GET", f"/admin/events/{world['event'].id}", None),
            (
                "POST",
                f"/admin/reviews/{uuid4()}/decision",
                {"decision": "VERIFIED", "reason": "Not permitted"},
            ),
            ("POST", f"/admin/events/{world['event'].id}/suspend", {"reason": "Not permitted"}),
        ]:
            response = await client.request(method, "/api/v1" + path, json=payload, headers=key())
            assert response.status_code == (401 if method == "GET" else 403), (path, response.text)


async def test_csrf_origin_and_suspended_reads(world):
    path = "/api/v1/me"
    for headers in [{"Origin": "https://untrusted.example"}, {"X-CSRF-Token": "wrong"}]:
        denied = await world["a"].patch(path, json={"display_name": "Changed"}, headers=headers)
        assert denied.status_code == 403
    async with world["factory"]() as db, db.begin():
        user = await db.get(User, world["users"][1].id)
        user.suspended = True
    blocked = await world["a"].get(f"/api/v1/events/{world['event'].id}")
    assert blocked.status_code == 403


async def test_anonymous_session_reuse_and_login_attempt_counter_survives_failure(world):
    peer = "198.51." + ".".join(str(x) for x in uuid4().bytes[:2])
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(peer, 1234)),
        base_url="http://test",
        headers={"Origin": "http://localhost:5173"},
    ) as client:
        session = await client.get("/api/v1/auth/session")
        assert session.status_code == 200
        cookie = client.cookies.get("mc_web")
        second = await client.get("/api/v1/auth/session")
        assert second.status_code == 200 and client.cookies.get("mc_web") == cookie
        assert "set-cookie" not in second.headers
        client.headers["X-CSRF-Token"] = session.json()["csrf_token"]
        for _ in range(5):
            result = await client.post(
                "/api/v1/auth/login",
                json={
                    "email": world["users"][1].email,
                    "password": "incorrect-password",
                },
            )
            assert result.status_code == 401, result.text
        blocked = await client.post(
            "/api/v1/auth/login",
            json={
                "email": world["users"][1].email,
                "password": "incorrect-password",
            },
        )
        assert blocked.status_code == 429, blocked.text
        assert 1 <= int(blocked.headers["retry-after"]) <= 900
    async with world["factory"]() as db:
        count = await db.scalar(
            select(func.count()).select_from(Session).where(Session.token_hash == digest(cookie))
        )
        assert count == 1


async def test_expired_anonymous_sessions_are_cleaned_without_removing_active_sessions(world, monkeypatch):
    from app.jobs import worker

    now = datetime.now(UTC)
    rows = [
        Session(id=uuid4(), token_hash=digest(str(uuid4())), csrf_token="test", kind="web", expires_at=expiry)
        for expiry in [now - timedelta(minutes=1), now + timedelta(minutes=30)]
    ]
    async with world["factory"]() as db, db.begin():
        db.add_all(rows)
    monkeypatch.setattr(worker, "session_factory", lambda: world["factory"])
    await worker.maintenance()
    async with world["factory"]() as db:
        assert await db.get(Session, rows[0].id) is None
        assert await db.get(Session, rows[1].id) is not None
