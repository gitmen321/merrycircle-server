import pytest
from sqlalchemy import event as sql_event

from app.database.models import Event
from app.services.shared import event_view, event_views

pytestmark = pytest.mark.integration


async def test_admin_events_include_private_drafts_and_validate_status(world):
    event_id = world["event"].id
    async with world["factory"]() as db, db.begin():
        row = await db.get(Event, event_id)
        row.status = "DRAFT"
    response = await world["admin"].get("/api/v1/admin/events?status=DRAFT")
    assert response.status_code == 200, response.text
    assert str(event_id) in [row["id"] for row in response.json()["items"]]
    detail = await world["admin"].get(f"/api/v1/admin/events/{event_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["event"]["status"] == "DRAFT"
    assert (await world["a"].get("/api/v1/admin/events")).status_code in (401, 403)
    assert (await world["a"].get(f"/api/v1/events/{event_id}")).status_code == 404
    invalid = await world["admin"].get("/api/v1/admin/events?status=PENDING")
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_STATUS"
    # Names are searched in SQL without downloading every directory page.
    search = world["users"][0].display_name
    organizers = await world["admin"].get("/api/v1/admin/organizers", params={"search": search})
    assert organizers.status_code == 200
    assert any(row["display_name"] == search for row in organizers.json()["items"])


async def test_batch_event_projection_preserves_private_fields_with_bounded_queries(world):
    async with world["factory"]() as db:
        row = await db.get(Event, world["event"].id)
        expected = await event_view(db, row, world["users"][1])
        queries = []
        engine = db.bind.sync_engine

        def count(*args):
            queries.append(1)

        sql_event.listen(engine, "before_cursor_execute", count)
        try:
            results = await event_views(db, [row] * 20, world["users"][1])
        finally:
            sql_event.remove(engine, "before_cursor_execute", count)
        assert len(queries) <= 8, len(queries)
        assert len(results) == 20
        for result in results:
            assert result.venue.address is None
            assert result.can_manage is False
            assert result.available_seats == expected.available_seats
            assert result.host_name == expected.host_name
        managed = (await event_views(db, [row], world["users"][0]))[0]
        assert managed.venue.address == "TOP SECRET ADDRESS"
        assert managed.can_manage is True


async def test_interests_require_confirmed_booking_and_are_private(world):
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    now = datetime.now(UTC)
    async with world["factory"]() as db, db.begin():
        row = await db.get(Event, world["event"].id)
        row.gift_enabled = True
        row.gift_opt_in_deadline = now + timedelta(days=1)
        row.planned_draw_time = now + timedelta(days=2)
    path = f"/api/v1/events/{world['event'].id}"
    status = (await world["a"].get(path + "/gift-status")).json()
    assert status["confirmed_seat"] is False
    denied = await world["a"].put(
        path + "/gift-enrollment", json={"interests": ["Books"], "hint": "A short book"}
    )
    assert denied.status_code == 403
    booking = await world["a"].post(path + "/bookings", headers={"Idempotency-Key": str(uuid4())})
    assert booking.status_code == 201
    status = (await world["a"].get(path + "/gift-status")).json()
    assert status["confirmed_seat"] is True
    saved = await world["a"].put(
        path + "/gift-enrollment", json={"interests": ["Books"], "hint": "A short book"}
    )
    assert saved.status_code == 200, saved.text
    own = (await world["a"].get(path + "/gift-status")).json()
    other = (await world["b"].get(path + "/gift-status")).json()
    assert own["interests"] == ["Books"]
    assert other["interests"] == []
    assert "A short book" not in str(other)
