from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event as sql_event

from app.database.models import Booking, Event, Notification, Venue
from app.services.shared import booking_view, booking_views

pytestmark = pytest.mark.integration


async def test_cursor_ties_filters_account_binding_and_inserts(world):
    now = datetime.now(UTC)
    async with world["factory"]() as db, db.begin():
        rows = [
            Notification(
                id=uuid4(),
                user_id=world["users"][1].id,
                kind="TEST",
                message=f"Notice {i}",
                href="/bookings",
                dedupe_key=str(uuid4()),
                created_at=now,
            )
            for i in range(5)
        ]
        db.add_all(rows)
    path = "/api/v1/notifications?pagination=cursor&page_size=2"
    first = await world["a"].get(path)
    assert first.status_code == 200, first.text
    payload = first.json()
    assert payload["total"] is None and payload["has_more"] is True
    token = payload["next_cursor"]
    assert (await world["b"].get(path + "&cursor=" + token)).status_code == 422
    assert (
        await world["a"].get(path.replace("page_size=2", "page_size=3") + "&cursor=" + token)
    ).status_code == 422
    async with world["factory"]() as db, db.begin():
        db.add(
            Notification(
                user_id=world["users"][1].id,
                kind="TEST",
                message="Newer",
                href="/bookings",
                dedupe_key=str(uuid4()),
                created_at=now + timedelta(minutes=1),
            )
        )
    ids = [row["id"] for row in payload["items"]]
    while payload["has_more"]:
        response = await world["a"].get(path + "&cursor=" + payload["next_cursor"])
        assert response.status_code == 200, response.text
        payload = response.json()
        ids.extend(row["id"] for row in payload["items"])
    assert len(ids) == len(set(ids)) == 5
    assert ids == [str(row.id) for row in sorted(rows, key=lambda row: row.id, reverse=True)]
    counted = await world["a"].get(path + "&include_total=true")
    assert counted.json()["total"] == 6
    assert "page" in (await world["a"].get("/api/v1/notifications?page=1")).json()


async def test_host_discovery_admin_cursors_and_private_fields(world):
    event_ids = []
    async with world["factory"]() as db, db.begin():
        original = await db.get(Event, world["event"].id)
        for i in range(4):
            values = {
                column.name: getattr(original, column.name)
                for column in Event.__table__.columns
                if column.name not in {"id", "created_at"}
            }
            values.update(title=f"Cursor event {i}", created_at=original.created_at)
            event = Event(**values)
            db.add(event)
            await db.flush()
            db.add(
                Venue(
                    event_id=event.id,
                    name="PRIVATE NAME",
                    address="PRIVATE ADDRESS",
                    venue_type="PRIVATE_VENUE",
                )
            )
            event_ids.append(str(event.id))
    for client, base in [
        (world["host"], "/host/events"),
        (world["a"], "/events"),
        (world["admin"], "/admin/events"),
    ]:
        url = "/api/v1" + base + "?pagination=cursor&page_size=2"
        seen, token = [], None
        while True:
            response = await client.get(url + ("&cursor=" + token if token else ""))
            assert response.status_code == 200, response.text
            payload = response.json()
            seen.extend(row["id"] for row in payload["items"])
            if client is world["a"]:
                assert "PRIVATE ADDRESS" not in response.text
            if not payload["has_more"]:
                break
            token = payload["next_cursor"]
            if base == "/events":
                assert (await client.get(url + "&theme=coffee&cursor=" + token)).status_code == 422
        assert len(seen) == len(set(seen))
        assert set(event_ids).issubset(seen)


async def test_bookings_projection_is_batched_and_matches_single_view(world):
    async with world["factory"]() as db, db.begin():
        row = Booking(
            user_id=world["users"][1].id,
            event_id=world["event"].id,
            state="CONFIRMED",
            display_reference=uuid4().hex[:12],
            ticket_paise=0,
            fee_paise=0,
            total_paise=0,
        )
        db.add(row)
        await db.flush()
        expected = await booking_view(db, row, world["users"][1])
        queries = []
        engine = db.bind.sync_engine

        def count(*args):
            queries.append(1)

        sql_event.listen(engine, "before_cursor_execute", count)
        try:
            result = await booking_views(db, [row] * 20, world["users"][1])
        finally:
            sql_event.remove(engine, "before_cursor_execute", count)
        assert len(queries) <= 12, len(queries)
        assert len(result) == 20
        assert result[0].event.venue.address == expected.event.venue.address
        assert result[0].state == expected.state
    page = await world["a"].get("/api/v1/me/bookings?pagination=cursor")
    assert page.status_code == 200 and page.json()["items"][0]["id"] == str(row.id)


async def test_attendee_cursor_uses_booking_time_and_keeps_authorization(world):
    import base64

    async with world["factory"]() as db, db.begin():
        now = datetime.now(UTC)
        for i in [1, 2]:
            db.add(
                Booking(
                    user_id=world["users"][i].id,
                    event_id=world["event"].id,
                    state="CONFIRMED",
                    display_reference=uuid4().hex[:12],
                    ticket_paise=0,
                    fee_paise=0,
                    total_paise=0,
                    created_at=now,
                )
            )
    path = f"/api/v1/events/{world['event'].id}/attendees?pagination=cursor&page_size=1"
    first = await world["host"].get(path)
    assert first.status_code == 200, first.text
    token = first.json()["next_cursor"]
    payload = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))[32:]
    assert all(user.display_name.encode() not in payload for user in world["users"])
    assert (await world["b"].get(path + "&cursor=" + token)).status_code == 404
    second = await world["host"].get(path + "&cursor=" + token)
    assert second.status_code == 200, second.text
    assert first.json()["items"][0]["id"] != second.json()["items"][0]["id"]
    assert second.json()["has_more"] is False
