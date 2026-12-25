from uuid import UUID

from sqlalchemy import and_, func, or_, select

from app.core.config import settings
from app.core.errors import require
from app.database.connection import clock
from app.database.models import Booking, Event, Membership, Organizer, Report, User, Venue
from app.database.pagination import paginate
from app.domain.rules import validate_event
from app.schemas.api import EventDraft, EventUpdate, ReportInput, Result
from app.services.base import BaseService
from app.services.media import authorize_cover
from app.services.shared import command, event_view, event_views, get_event, notify, occupied_predicate


async def organization_permission(db, organization_id, user):
    if organization_id:
        require(
            await db.scalar(
                select(Membership.id).where(
                    Membership.organization_id == organization_id,
                    Membership.user_id == user.id,
                    Membership.role.in_(["OWNER", "MANAGER"]),
                )
            )
        )


class EventsService(BaseService):
    async def discovery(
        self,
        city: str,
        category: str,
        theme: str,
        price: str,
        gift: bool,
        date_from: str,
        date_to: str,
        page: int,
        page_size: int,
        sort: str,
        pagination="offset",
        cursor=None,
        include_total=False,
    ):
        db = self.db
        ctx = self.ctx
        now = await clock(db)
        stmt = (
            select(Event).join(User, Event.owner_id == User.id).join(Organizer, Organizer.user_id == User.id)
        )
        stmt = stmt.where(
            Event.status == "PUBLISHED",
            Event.suspended.is_(False),
            User.suspended.is_(False),
            Event.visibility == "PUBLIC",
            Event.ends_at > now,
            Event.starts_at.is_not(None),
        )
        if settings().public_review_required:
            stmt = stmt.where(Organizer.review_status == "VERIFIED")
        if city:
            stmt = stmt.where(func.lower(Event.city) == city.lower())
        if category:
            stmt = stmt.where(Event.category == category)
        if theme:
            require(
                theme in {"christmas", "new_year", "coffee", "custom"},
                "INVALID_THEME",
                "Choose a valid theme.",
                422,
            )
            stmt = stmt.where(Event.theme == theme)
        if price == "free":
            stmt = stmt.where(Event.ticket_price_paise == 0)
        elif price == "paid":
            stmt = stmt.where(Event.ticket_price_paise > 0)
        if gift:
            stmt = stmt.where(Event.gift_enabled.is_(True))
        from datetime import datetime

        try:
            for value, lower in [(date_from, True), (date_to, False)]:
                if value:
                    parsed = datetime.fromisoformat(value)
                    require(
                        parsed.tzinfo is not None, "INVALID_DATE", "Date filters need a timezone offset.", 422
                    )
                    stmt = stmt.where(Event.starts_at >= parsed if lower else Event.starts_at <= parsed)
        except ValueError:
            require(False, "INVALID_DATE", "Use an ISO date with timezone offset.", 422)
        require(sort in {"date", "newest", "price"}, "INVALID_SORT", "Choose date, newest or price.", 422)
        ordering = {
            "date": Event.starts_at,
            "newest": Event.created_at,
            "price": Event.ticket_price_paise,
        }[sort]
        from app.core.redis_cache import public_cache

        cacheable = pagination == "cursor" and page == 1 and not cursor and not include_total
        if not cacheable:
            import logging

            logging.getLogger("merrycircle").info(
                '{"code":"CACHE_SKIPPED","operation":"discovery_non_cacheable"}'
            )
        cache_key = public_cache.key(
            [
                city,
                category,
                theme,
                price,
                gift,
                date_from,
                date_to,
                sort,
                page_size,
                str(ctx.user.id) if ctx.user else None,
            ]
        )
        generation = public_cache.generation
        cached, epoch = await public_cache.get(cache_key) if cacheable else (None, None)
        rows = None
        if isinstance(cached, dict) and isinstance(cached.get("ids"), list):
            try:
                ids = [UUID(value) for value in cached["ids"]]
                # Recheck publication, host eligibility, filters and access in PostgreSQL.
                current = (await db.scalars(stmt.where(Event.id.in_(ids)))).all()
                by_id = {row.id: row for row in current}
                if ids and len(by_id) == len(ids):
                    rows = [by_id[value] for value in ids]
                    metadata = cached["metadata"]
            except (ValueError, KeyError, TypeError):
                rows = None
        if rows is None:
            rows, metadata = await paginate(
                db,
                stmt,
                Event,
                ordering,
                scope="discovery",
                actor=ctx.user.id if ctx.user else None,
                filters=[city.lower(), category, theme, price, gift, date_from, date_to, sort],
                descending=sort == "newest",
                page=page,
                page_size=page_size,
                pagination=pagination,
                cursor=cursor,
                include_total=include_total,
                allow_null=False,
            )
            if cacheable:
                await public_cache.put(
                    cache_key, {"ids": [str(row.id) for row in rows], "metadata": metadata}, generation, epoch
                )
        return {
            "items": await event_views(db, rows, ctx.user),
            **metadata,
        }

    async def host_events(
        self, page: int, page_size: int, pagination="offset", cursor=None, include_total=False
    ):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        organizations = select(Membership.organization_id).where(
            Membership.user_id == user.id, Membership.role.in_(["OWNER", "MANAGER"])
        )
        stmt = select(Event).where(
            or_(
                and_(Event.organization_id.is_(None), Event.owner_id == user.id),
                Event.organization_id.in_(organizations),
            )
        )
        rows, metadata = await paginate(
            db,
            stmt,
            Event,
            Event.created_at,
            scope="host-events",
            filters=[],
            actor=user.id,
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )
        return {
            "items": await event_views(db, rows, user),
            **metadata,
        }

    async def detail(self, event_id: UUID):
        db = self.db
        ctx = self.ctx
        return await event_view(db, await get_event(db, event_id, ctx.user), ctx.user)

    async def create_event(self, data: EventDraft, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await organization_permission(db, data.organization_id, user)

        async def action():
            require(
                await db.scalar(select(Organizer.id).where(Organizer.user_id == user.id)),
                "ORGANIZER_PROFILE_REQUIRED",
                "Create your organizer profile first.",
                403,
            )
            await organization_permission(db, data.organization_id, user)
            cover = await authorize_cover(db, data.cover_asset_id, user)
            values = data.model_dump(exclude={"venue"})
            event = Event(owner_id=user.id, **values)
            venue = Venue(**data.venue.model_dump())
            validate_event(event, venue, await clock(db))
            db.add(event)
            await db.flush()
            if cover:
                cover.event_id = event.id
            venue.event_id = event.id
            db.add(venue)
            await db.flush()
            return {"id": str(event.id)}

        result = await command(
            db, user, "create-event", idempotency_key, data.model_dump(mode="json"), auth, action
        )
        return await event_view(db, await db.get(Event, UUID(result["id"])), user)

    async def edit_event(self, event_id: UUID, data: EventUpdate, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(db, event_id, user, management=True)

        async def action():
            event = await get_event(db, event_id, user, management=True, lock=True)
            require(
                event.version == data.version,
                "STALE_VERSION",
                "Another edit was saved. Reload before saving.",
            )
            require(event.status in {"DRAFT", "PUBLISHED"}, "EVENT_READ_ONLY", "This event is read-only.")
            fields = data.model_dump(exclude_unset=True, exclude={"version", "venue"})
            # Nullable schedule fields support drafts; nonnullable fields must not be null.
            nullable = {
                "organization_id",
                "starts_at",
                "ends_at",
                "booking_deadline",
                "cancellation_deadline",
                "gift_opt_in_deadline",
                "planned_draw_time",
            }
            require(
                all(v is not None or k in nullable for k, v in fields.items()),
                "INVALID_FIELD",
                "A required field cannot be empty.",
                422,
            )
            if event.status != "DRAFT":
                require(
                    "organization_id" not in fields or fields["organization_id"] == event.organization_id,
                    "OWNERSHIP_FROZEN",
                    "Organization cannot change after publication.",
                )
                require(
                    "timezone" not in fields or fields["timezone"] == event.timezone,
                    "TIMEZONE_FROZEN",
                    "Time zone cannot change after publication.",
                )
            await organization_permission(db, fields.get("organization_id", event.organization_id), user)
            cover = await authorize_cover(
                db, fields.get("cover_asset_id", event.cover_asset_id), user, event.id
            )
            if cover:
                cover.event_id = event.id
            now = await clock(db)
            occupied = await db.scalar(
                select(func.count())
                .select_from(Booking)
                .where(Booking.event_id == event.id, occupied_predicate(now))
            )
            require(
                fields.get("capacity", event.capacity) >= occupied,
                "CAPACITY_OCCUPIED",
                f"At least {occupied} seats are booked or held.",
            )
            if event.drawn_at:
                frozen = {
                    "gift_enabled",
                    "gift_budget_paise",
                    "gift_opt_in_deadline",
                    "planned_draw_time",
                    "gift_instructions",
                }
                require(
                    all(fields[k] == getattr(event, k) for k in frozen & fields.keys()),
                    "EXCHANGE_FROZEN",
                    "Completed gift draws cannot be changed.",
                )
            venue = await db.scalar(select(Venue).where(Venue.event_id == event.id))
            changed = any(k in fields and fields[k] != getattr(event, k) for k in {"starts_at", "ends_at"})
            if "venue" in data.model_fields_set:
                changed = changed or any(
                    value != getattr(venue, key) for key, value in data.venue.model_dump().items()
                )
            if (
                event.status == "PUBLISHED"
                and "starts_at" in fields
                and fields["starts_at"] != event.starts_at
            ):
                require(
                    fields["starts_at"] and fields["starts_at"] > now,
                    "INVALID_TIMING",
                    "A changed start must be in the future.",
                    422,
                )
            for key, value in fields.items():
                setattr(event, key, value)
            if "venue" in data.model_fields_set:
                for key, value in data.venue.model_dump().items():
                    setattr(venue, key, value)
            validate_event(event, venue, now, publish=event.status == "PUBLISHED")
            event.version += 1
            await db.flush()
            if changed and event.status == "PUBLISHED":
                users = (
                    await db.scalars(
                        select(Booking.user_id).where(
                            Booking.event_id == event.id, Booking.state == "CONFIRMED"
                        )
                    )
                ).all()
                for uid in users:
                    await notify(
                        db,
                        uid,
                        "EVENT_CHANGED",
                        f"/events/{event.id}",
                        f"event-change:{event.id}:{event.version}:{uid}",
                    )
            return {"id": str(event.id)}

        result = await command(
            db,
            user,
            f"edit-event:{event_id}",
            idempotency_key,
            data.model_dump(mode="json", exclude_unset=True),
            auth,
            action,
        )
        return await event_view(db, await db.get(Event, UUID(result["id"])), user)

    async def publish(self, event_id: UUID, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(db, event_id, user, management=True)

        async def action():
            event = await get_event(db, event_id, user, management=True, lock=True)
            require(
                event.status in {"DRAFT", "PUBLISHED"}, "EVENT_READ_ONLY", "This event cannot be published."
            )
            require(not event.suspended, "EVENT_SUSPENDED", "This event is suspended.")
            profile = await db.scalar(select(Organizer).where(Organizer.user_id == event.owner_id))
            owner = await db.get(User, event.owner_id)
            require(not owner.suspended, "HOST_SUSPENDED", "Host access is suspended.")
            require(
                event.visibility != "PUBLIC"
                or not settings().public_review_required
                or profile.review_status == "VERIFIED",
                "PUBLISH_REVIEW_REQUIRED",
                "Public events require Demo verification.",
                403,
            )
            venue = await db.scalar(select(Venue).where(Venue.event_id == event.id))
            validate_event(event, venue, await clock(db), publish=True, initial_publication=True)
            if event.status != "PUBLISHED":
                event.status = "PUBLISHED"
                event.version += 1
            return {"id": str(event.id)}

        await command(db, user, f"publish:{event_id}", idempotency_key, {}, auth, action)
        return await event_view(db, await db.get(Event, event_id), user)

    async def report(self, event_id: UUID, data: ReportInput, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(db, event_id, user)

        async def action():
            await get_event(db, event_id, user)
            row = Report(event_id=event_id, reporter_id=user.id, **data.model_dump())
            db.add(row)
            await db.flush()
            return Result(id=row.id, status="RECEIVED")

        return await command(db, user, f"report:{event_id}", idempotency_key, data.model_dump(), auth, action)
