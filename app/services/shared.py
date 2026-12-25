import json
import secrets
from datetime import timedelta
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.auth.passwords import digest
from app.core.config import settings
from app.core.errors import require
from app.database.connection import clock
from app.database.models import (
    Assignment,
    Booking,
    CheckIn,
    CoverAsset,
    Enrollment,
    Event,
    Idempotency,
    Job,
    Membership,
    Organizer,
    Payment,
    Redemption,
    User,
    Venue,
)
from app.schemas.api import BookingView, EventView, VenueView


async def managed(db, event: Event, user: User | None):
    if user is None or user.suspended:
        return False
    if event.organization_id:
        return bool(
            await db.scalar(
                select(Membership.id).where(
                    Membership.organization_id == event.organization_id,
                    Membership.user_id == user.id,
                    Membership.role.in_(["OWNER", "MANAGER"]),
                )
            )
        )
    return event.owner_id == user.id


async def get_event(db, event_id: UUID, user=None, management=False, lock=False):
    stmt = select(Event).where(Event.id == event_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    event = await db.scalar(stmt)
    require(event is not None)
    can_manage = await managed(db, event, user)
    if management:
        require(can_manage)
    elif not can_manage:
        previous = user and await db.scalar(
            select(Booking.id).where(Booking.event_id == event.id, Booking.user_id == user.id)
        )
        invited = user and await db.scalar(
            select(Redemption.id).where(Redemption.event_id == event.id, Redemption.user_id == user.id)
        )
        require((event.status != "DRAFT" and (event.visibility != "INVITE_ONLY" or invited)) or previous)
    return event


async def eligible(db, event):
    now = await clock(db)
    owner = await db.get(User, event.owner_id)
    profile = await db.scalar(select(Organizer).where(Organizer.user_id == event.owner_id))
    reviewed = (
        event.visibility != "PUBLIC"
        or not settings().public_review_required
        or (profile and profile.review_status == "VERIFIED")
    )
    require(
        event.status == "PUBLISHED" and not event.suspended and owner and not owner.suspended and reviewed,
        "EVENT_UNAVAILABLE",
        "This gathering is not accepting activity right now.",
    )
    require(event.ends_at and now < event.ends_at, "EVENT_ENDED", "This gathering has ended.")
    return now


def occupied_predicate(now):
    return or_(Booking.state == "CONFIRMED", and_(Booking.state == "HELD", Booking.hold_expires_at > now))


async def expire_holds(db, event_id, now):
    await db.execute(
        update(Booking)
        .where(Booking.event_id == event_id, Booking.state == "HELD", Booking.hold_expires_at <= now)
        .values(state="EXPIRED")
    )
    ids = select(Booking.id).where(Booking.event_id == event_id, Booking.state == "EXPIRED")
    await db.execute(
        update(Payment)
        .where(Payment.booking_id.in_(ids), Payment.status == "PENDING")
        .values(status="FAILED")
    )


async def invalidate_holds(db, event):
    """Caller holds the event lock. Restoration must not revive a suspended hold."""
    await expire_holds(db, event.id, await clock(db))
    holds = (
        await db.scalars(
            select(Booking)
            .where(Booking.event_id == event.id, Booking.state == "HELD")
            .order_by(Booking.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    ids = [b.id for b in holds]
    for booking in holds:
        booking.state = "CANCELLED"
        booking.cancellation_reason = "Administrative suspension"
    if ids:
        await db.execute(
            update(Payment)
            .where(Payment.booking_id.in_(ids), Payment.status == "PENDING")
            .values(status="FAILED")
        )


async def event_views(db, events, user=None):
    """Load list dependencies once per page, rather than once per event."""
    if not events:
        return []
    now = await clock(db)
    ids = [event.id for event in events]
    owner_ids = {event.owner_id for event in events}
    venues = {
        row.event_id: row for row in (await db.scalars(select(Venue).where(Venue.event_id.in_(ids)))).all()
    }
    hosts = {row.id: row for row in (await db.scalars(select(User).where(User.id.in_(owner_ids)))).all()}
    profiles = {
        row.user_id: row
        for row in (await db.scalars(select(Organizer).where(Organizer.user_id.in_(owner_ids)))).all()
    }
    counts = {
        row.event_id: row
        for row in (
            await db.execute(
                select(
                    Booking.event_id,
                    func.count().filter(Booking.state == "CONFIRMED").label("confirmed"),
                    func.count().filter(occupied_predicate(now)).label("occupied"),
                    func.count()
                    .filter(
                        and_(Booking.state == "CONFIRMED", Booking.user_id == (user.id if user else None))
                    )
                    .label("own"),
                )
                .where(Booking.event_id.in_(ids))
                .group_by(Booking.event_id)
            )
        ).all()
    }
    organizations = set()
    if user and not user.suspended:
        organizations = set(
            (
                await db.scalars(
                    select(Membership.organization_id).where(
                        Membership.user_id == user.id,
                        Membership.role.in_(["OWNER", "MANAGER"]),
                    )
                )
            ).all()
        )
    cover_ids = [
        UUID(event.cover_asset_id)
        for event in events
        if event.cover_asset_id not in {"photo0", "photo1", "photo2", "photo3"}
    ]
    covers = (
        {
            str(row.id): row
            for row in (await db.scalars(select(CoverAsset).where(CoverAsset.id.in_(cover_ids)))).all()
        }
        if cover_ids
        else {}
    )
    result = []
    for event in events:
        count = counts.get(event.id)
        manager = bool(
            user
            and not user.suspended
            and (
                event.organization_id in organizations if event.organization_id else event.owner_id == user.id
            )
        )
        result.append(
            await event_view(
                db,
                event,
                user,
                preloaded={
                    "now": now,
                    "manager": manager,
                    "confirmed": count.confirmed if count else 0,
                    "occupied": count.occupied if count else 0,
                    "own": bool(count and count.own),
                    "venue": venues[event.id],
                    "host": hosts[event.owner_id],
                    "profile": profiles.get(event.owner_id),
                    "cover": covers.get(event.cover_asset_id),
                },
            )
        )
    return result


async def event_view(db, event, user=None, admin_private=False, preloaded=None):
    from app.services.cloudinary import delivery

    if preloaded is not None:
        now, manager = preloaded["now"], preloaded["manager"]
        confirmed, occupied, own_confirmed = preloaded["confirmed"], preloaded["occupied"], preloaded["own"]
        venue, host, profile = preloaded["venue"], preloaded["host"], preloaded["profile"]
    else:
        now = await clock(db)
        manager = await managed(db, event, user)
        confirmed = await db.scalar(
            select(func.count())
            .select_from(Booking)
            .where(Booking.event_id == event.id, Booking.state == "CONFIRMED")
        )
        occupied = await db.scalar(
            select(func.count())
            .select_from(Booking)
            .where(Booking.event_id == event.id, occupied_predicate(now))
        )
        own_confirmed = bool(
            user
            and await db.scalar(
                select(Booking.id).where(
                    Booking.event_id == event.id, Booking.user_id == user.id, Booking.state == "CONFIRMED"
                )
            )
        )
        venue = await db.scalar(select(Venue).where(Venue.event_id == event.id))
        host = await db.get(User, event.owner_id)
        profile = await db.scalar(select(Organizer).where(Organizer.user_id == event.owner_id))
    private = venue.venue_type == "PRIVATE_VENUE" and not (manager or own_confirmed or admin_private)
    fields = {name: getattr(event, name) for name in EventView.model_fields if hasattr(event, name)}
    illustration = event.cover_asset_id in {"photo0", "photo1", "photo2", "photo3"}
    if illustration:
        cover_url, cover_srcset = delivery(event.cover_asset_id, 1797764868)
    else:
        asset = (
            preloaded["cover"]
            if preloaded is not None
            else await db.get(CoverAsset, UUID(event.cover_asset_id))
        )
        cover_url, cover_srcset = (
            delivery(asset.public_id, asset.provider_version)
            if asset and asset.state == "READY"
            else (None, None)
        )
    fields.update(
        cover_url=cover_url,
        cover_srcset=cover_srcset,
        cover_is_illustration=illustration,
        status="COMPLETED"
        if event.status == "PUBLISHED" and event.ends_at and event.ends_at <= now
        else event.status,
        available_seats=max(0, event.capacity - occupied),
        confirmed_count=confirmed,
        host_name=host.display_name,
        host_description=profile.description if profile else "",
        demo_verified=bool(profile and profile.review_status == "VERIFIED"),
        can_manage=manager,
        platform_fee_bps=settings().platform_fee_bps,
        server_time=now,
        venue=VenueView(
            venue_type=venue.venue_type,
            general_area=venue.general_area,
            description="" if private else venue.description,
            name=None if private else venue.name,
            address=None if private else venue.address,
            arrival_instructions=None if private else venue.arrival_instructions,
            accessibility=venue.accessibility,
            map_link=None if private else venue.map_link,
            address_hidden=private,
            permission_confirmed=venue.permission_confirmed if manager or admin_private else None,
        ),
    )
    return EventView(**fields)


async def booking_view(db, booking, user):
    now = await clock(db)
    state = "EXPIRED" if booking.state == "HELD" and booking.hold_expires_at <= now else booking.state
    payment = await db.scalar(select(Payment).where(Payment.booking_id == booking.id))
    values = {name: getattr(booking, name) for name in BookingView.model_fields if hasattr(booking, name)}
    values.update(
        state=state,
        server_time=now,
        checked_in=bool(await db.scalar(select(CheckIn.id).where(CheckIn.booking_id == booking.id))),
        payment_status=payment.status if payment else None,
        event=await event_view(db, await db.get(Event, booking.event_id), user),
    )
    return BookingView(**values)


async def booking_views(db, bookings, user):
    if not bookings:
        return []
    now = await clock(db)
    ids = [row.id for row in bookings]
    payments = {
        row.booking_id: row
        for row in (await db.scalars(select(Payment).where(Payment.booking_id.in_(ids)))).all()
    }
    checked = set((await db.scalars(select(CheckIn.booking_id).where(CheckIn.booking_id.in_(ids)))).all())
    events = (await db.scalars(select(Event).where(Event.id.in_({row.event_id for row in bookings})))).all()
    views = await event_views(db, events, user)
    by_id = {view.id: view for view in views}
    result = []
    for row in bookings:
        values = {name: getattr(row, name) for name in BookingView.model_fields if hasattr(row, name)}
        payment = payments.get(row.id)
        values.update(
            state="EXPIRED" if row.state == "HELD" and row.hold_expires_at <= now else row.state,
            server_time=now,
            checked_in=row.id in checked,
            payment_status=payment.status if payment else None,
            event=by_id[row.event_id],
        )
        result.append(BookingView(**values))
    return result


async def own_booking(db, booking_id, user):
    booking = await db.get(Booking, booking_id)
    require(booking and booking.user_id == user.id)
    return booking


async def command(db, actor, operation, key, payload, authorize, action):
    require(
        key and 8 <= len(key) <= 200,
        "IDEMPOTENCY_KEY_REQUIRED",
        "Supply an idempotency key for this action.",
        422,
    )
    await authorize()
    fingerprint = digest(json.dumps(jsonable_encoder(payload), sort_keys=True, separators=(",", ":")))
    now = await clock(db)
    stmt = (
        insert(Idempotency)
        .values(
            actor_id=actor.id,
            operation=operation,
            key_hash=digest(key),
            fingerprint=fingerprint,
            expires_at=now + timedelta(days=7),
        )
        .on_conflict_do_nothing(index_elements=["actor_id", "operation", "key_hash"])
    )
    await db.execute(stmt)
    row = await db.scalar(
        select(Idempotency)
        .where(
            Idempotency.actor_id == actor.id,
            Idempotency.operation == operation,
            Idempotency.key_hash == digest(key),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    require(
        row.fingerprint == fingerprint, "IDEMPOTENCY_KEY_REUSED", "This key was used for a different request."
    )
    if row.result is not None:
        await authorize()
        return row.result
    result = await action()
    row.result = jsonable_encoder(result)
    await db.flush()
    return row.result


async def notify(db, user_id, kind, href, dedupe):
    # No user-provided content or private gift/location fields enter notification work.
    messages = {
        "BOOKING_CONFIRMED": "Your seat is confirmed. Open your pass for details.",
        "EVENT_CHANGED": "Your gathering has updated date or arrival details.",
        "EVENT_CANCELLED": "Your gathering was cancelled. Open your booking for details.",
        "GIFT_AVAILABLE": "Your gift exchange is ready. Open it privately.",
        "GIFT_INTERVENTION": "A gift exchange needs attention. Open the gathering for details.",
        "REVIEW_DECIDED": "Your demo organizer review has an update.",
        "ACCESS_CHANGED": "Access to a gathering has changed. Open it for the current status.",
    }
    stmt = (
        insert(Job)
        .values(
            dedupe_key=dedupe,
            kind="NOTIFICATION",
            payload={
                "user_id": str(user_id),
                "kind": kind,
                "message": messages[kind],
                "href": href,
            },
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
    )
    await db.execute(stmt)


async def withdraw_gift(db, event, user_id):
    enrollment = await db.scalar(
        select(Enrollment).where(Enrollment.event_id == event.id, Enrollment.user_id == user_id)
    )
    if not enrollment or enrollment.withdrawn:
        return
    enrollment.withdrawn = True
    if event.drawn_at:
        for user in {event.owner_id, user_id}:
            await notify(
                db, user, "GIFT_INTERVENTION", f"/events/{event.id}/gifts", f"withdraw:{enrollment.id}:{user}"
            )
        affected = (
            await db.scalars(
                select(Assignment).where(
                    Assignment.event_id == event.id,
                    or_(Assignment.giver_id == enrollment.id, Assignment.recipient_id == enrollment.id),
                )
            )
        ).all()
        for assignment in affected:
            other_id = (
                assignment.recipient_id if assignment.giver_id == enrollment.id else assignment.giver_id
            )
            other = await db.get(Enrollment, other_id)
            await notify(
                db,
                other.user_id,
                "GIFT_INTERVENTION",
                f"/events/{event.id}/gifts",
                f"withdraw:{enrollment.id}:{other.user_id}",
            )


async def empty_authorize():
    return None


def reference():
    return secrets.token_hex(6).upper()
