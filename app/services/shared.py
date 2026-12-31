import json
import secrets
from uuid import UUID

from app.auth.passwords import digest
from app.core.config import settings
from app.core.errors import require
from app.database.models import (
    Booking,
    CoverAsset,
    Enrollment,
    Event,
    User,
)
from app.domain.serialization import json_value
from app.repositories.shared import SharedRepository
from app.schemas.api import BookingView, EventView, VenueView


async def managed(repository, event: Event, user: User | None):
    repository = SharedRepository.coerce(repository)
    if user is None or user.suspended:
        return False
    if event.organization_id:
        return bool(await repository.management_membership(event, user))
    return event.owner_id == user.id


async def get_event(repository, event_id: UUID, user=None, management=False, lock=False):
    repository = SharedRepository.coerce(repository)
    event = await repository.event_for_access(event_id, lock=lock)
    require(event is not None)
    can_manage = await managed(repository, event, user)
    if management:
        require(can_manage)
    elif not can_manage:
        previous = user and await repository.previous_booking_id(event, user)
        invited = user and await repository.invitation_redemption_id(event, user)
        require((event.status != "DRAFT" and (event.visibility != "INVITE_ONLY" or invited)) or previous)
    return event


async def eligible(repository, event):
    repository = SharedRepository.coerce(repository)
    now = await repository.now()
    owner = await repository.get(User, event.owner_id)
    profile = await repository.event_host_profile(event)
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


async def expire_holds(repository, event_id, now):
    repository = SharedRepository.coerce(repository)
    await repository.expire_event_holds(event_id, now)


async def invalidate_holds(repository, event):
    """Caller holds the event lock. Restoration must not revive a suspended hold."""
    repository = SharedRepository.coerce(repository)
    await expire_holds(repository, event.id, await repository.now())
    holds = (await repository.lock_event_holds(event)).all()
    ids = [b.id for b in holds]
    for booking in holds:
        booking.state = "CANCELLED"
        booking.cancellation_reason = "Administrative suspension"
    if ids:
        await repository.fail_pending_payments(ids)


async def event_views(repository, events, user=None):
    """Load list dependencies once per page, rather than once per event."""
    repository = SharedRepository.coerce(repository)
    if not events:
        return []
    now = await repository.now()
    ids = [event.id for event in events]
    owner_ids = {event.owner_id for event in events}
    venues = {row.event_id: row for row in (await repository.event_venues(ids)).all()}
    hosts = {row.id: row for row in (await repository.host_accounts(owner_ids)).all()}
    profiles = {row.user_id: row for row in (await repository.host_profiles(owner_ids)).all()}
    counts = {row.event_id: row for row in (await repository.event_booking_counts(ids, now, user)).all()}
    organizations = set()
    if user and not user.suspended:
        organizations = set((await repository.managed_organization_ids(user)).all())
    cover_ids = [
        UUID(event.cover_asset_id)
        for event in events
        if event.cover_asset_id not in {"photo0", "photo1", "photo2", "photo3"}
    ]
    covers = (
        {str(row.id): row for row in (await repository.cover_assets(cover_ids)).all()} if cover_ids else {}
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
                repository,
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


async def event_view(repository, event, user=None, admin_private=False, preloaded=None):
    repository = SharedRepository.coerce(repository)
    from app.integrations.cloudinary import delivery

    if preloaded is not None:
        now, manager = preloaded["now"], preloaded["manager"]
        confirmed, occupied, own_confirmed = preloaded["confirmed"], preloaded["occupied"], preloaded["own"]
        venue, host, profile = preloaded["venue"], preloaded["host"], preloaded["profile"]
    else:
        now = await repository.now()
        manager = await managed(repository, event, user)
        confirmed = await repository.confirmed_seat_count(event)
        occupied = await repository.occupied_seat_count(event, now)
        own_confirmed = bool(user and await repository.confirmed_booking_id(event, user))
        venue = await repository.event_venue(event)
        host = await repository.get(User, event.owner_id)
        profile = await repository.event_host_profile(event)
    private = venue.venue_type == "PRIVATE_VENUE" and not (manager or own_confirmed or admin_private)
    fields = {name: getattr(event, name) for name in EventView.model_fields if hasattr(event, name)}
    illustration = event.cover_asset_id in {"photo0", "photo1", "photo2", "photo3"}
    if illustration:
        cover_url, cover_srcset = delivery(event.cover_asset_id, 1797764868)
    else:
        asset = (
            preloaded["cover"]
            if preloaded is not None
            else await repository.get(CoverAsset, UUID(event.cover_asset_id))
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


async def booking_view(repository, booking, user):
    repository = SharedRepository.coerce(repository)
    now = await repository.now()
    state = "EXPIRED" if booking.state == "HELD" and booking.hold_expires_at <= now else booking.state
    payment = await repository.booking_payment(booking)
    values = {name: getattr(booking, name) for name in BookingView.model_fields if hasattr(booking, name)}
    values.update(
        state=state,
        server_time=now,
        checked_in=bool(await repository.check_in_id(booking)),
        payment_status=payment.status if payment else None,
        event=await event_view(repository, await repository.get(Event, booking.event_id), user),
    )
    return BookingView(**values)


async def booking_views(repository, bookings, user):
    repository = SharedRepository.coerce(repository)
    if not bookings:
        return []
    now = await repository.now()
    ids = [row.id for row in bookings]
    payments = {row.booking_id: row for row in (await repository.booking_payments(ids)).all()}
    checked = set((await repository.checked_in_booking_ids(ids)).all())
    events = (await repository.booking_events(bookings)).all()
    views = await event_views(repository, events, user)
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


async def own_booking(repository, booking_id, user):
    repository = SharedRepository.coerce(repository)
    booking = await repository.get(Booking, booking_id)
    require(booking and booking.user_id == user.id)
    return booking


async def command(repository, actor, operation, key, payload, authorize, action):
    repository = SharedRepository.coerce(repository)
    require(
        key and 8 <= len(key) <= 200,
        "IDEMPOTENCY_KEY_REQUIRED",
        "Supply an idempotency key for this action.",
        422,
    )
    await authorize()
    fingerprint = digest(json.dumps(json_value(payload), sort_keys=True, separators=(",", ":")))
    now = await repository.now()
    row = await repository.lock_idempotency(actor.id, operation, digest(key), fingerprint, now)
    require(
        row.fingerprint == fingerprint, "IDEMPOTENCY_KEY_REUSED", "This key was used for a different request."
    )
    if row.result is not None:
        await authorize()
        return row.result
    result = await action()
    row.result = json_value(result)
    await repository.flush()
    return row.result


async def notify(repository, user_id, kind, href, dedupe):
    # No user-provided content or private gift/location fields enter notification work.
    repository = SharedRepository.coerce(repository)
    messages = {
        "BOOKING_CONFIRMED": "Your seat is confirmed. Open your pass for details.",
        "EVENT_CHANGED": "Your gathering has updated date or arrival details.",
        "EVENT_CANCELLED": "Your gathering was cancelled. Open your booking for details.",
        "GIFT_AVAILABLE": "Your gift exchange is ready. Open it privately.",
        "GIFT_INTERVENTION": "A gift exchange needs attention. Open the gathering for details.",
        "REVIEW_DECIDED": "Your demo organizer review has an update.",
        "ACCESS_CHANGED": "Access to a gathering has changed. Open it for the current status.",
    }
    await repository.enqueue_notification(user_id, kind, messages[kind], href, dedupe)


async def withdraw_gift(repository, event, user_id):
    repository = SharedRepository.coerce(repository)
    enrollment = await repository.gift_enrollment(event, user_id)
    if not enrollment or enrollment.withdrawn:
        return
    enrollment.withdrawn = True
    if event.drawn_at:
        for user in {event.owner_id, user_id}:
            await notify(
                repository,
                user,
                "GIFT_INTERVENTION",
                f"/events/{event.id}/gifts",
                f"withdraw:{enrollment.id}:{user}",
            )
        affected = (await repository.affected_gift_assignments(enrollment, event)).all()
        for assignment in affected:
            other_id = (
                assignment.recipient_id if assignment.giver_id == enrollment.id else assignment.giver_id
            )
            other = await repository.get(Enrollment, other_id)
            await notify(
                repository,
                other.user_id,
                "GIFT_INTERVENTION",
                f"/events/{event.id}/gifts",
                f"withdraw:{enrollment.id}:{other.user_id}",
            )


async def empty_authorize():
    return None


def reference():
    return secrets.token_hex(6).upper()
