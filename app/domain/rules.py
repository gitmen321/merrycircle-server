import secrets

from app.core.errors import require


def fee_paise(ticket: int, bps: int) -> int:
    return (ticket * bps + 5000) // 10000


def gift_cycle(ids: list):
    require(
        len(ids) >= 2, "INSUFFICIENT_GIFT_PARTICIPANTS", "At least two confirmed opted-in people are needed."
    )
    shuffled = list(ids)
    secrets.SystemRandom().shuffle(shuffled)
    return list(zip(shuffled, shuffled[1:] + shuffled[:1], strict=True))


def validate_event(event, venue, now, publish=False, initial_publication=False):
    from app.core.config import settings

    require(
        event.capacity <= settings().capacity_limit,
        "CAPACITY_LIMIT",
        "Capacity exceeds the pilot limit.",
        422,
    )
    if event.starts_at and event.ends_at:
        require(event.starts_at < event.ends_at, "INVALID_TIMING", "End must be after start.", 422)
    for deadline in (event.booking_deadline, event.cancellation_deadline):
        if deadline and event.starts_at:
            require(
                deadline <= event.starts_at, "INVALID_TIMING", "Deadline cannot be after event start.", 422
            )
    if event.gift_enabled and event.gift_opt_in_deadline and event.planned_draw_time and event.starts_at:
        require(
            event.gift_opt_in_deadline <= event.planned_draw_time < event.starts_at,
            "INVALID_GIFT_TIMING",
            "Gift enrollment must close before draw, before event start.",
            422,
        )
    if publish:
        require(
            all(
                (
                    event.title,
                    event.description,
                    event.city,
                    event.starts_at,
                    event.ends_at,
                    event.booking_deadline,
                    event.arrival_overview,
                    event.greeter_label,
                    venue.name,
                    venue.address,
                    venue.permission_confirmed,
                )
            ),
            "EVENT_INCOMPLETE",
            "Complete essentials, schedule, venue permission, and arrival guidance.",
            422,
        )
        require(
            (event.starts_at > now and event.booking_deadline > now)
            if initial_publication
            else event.ends_at > now,
            "EVENT_IN_PAST",
            "Start and booking deadline must be in the future.",
            422,
        )
        if event.gift_enabled:
            require(
                event.gift_opt_in_deadline and event.planned_draw_time and event.gift_instructions,
                "GIFT_INCOMPLETE",
                "Complete gifting deadlines and instructions.",
                422,
            )
