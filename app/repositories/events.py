"Events persistence; shares the request transaction and never commits."

from uuid import UUID

from sqlalchemy import and_, func, or_, select

from app.database.connection import clock
from app.database.models import Booking, Event, Membership, Organizer, User, Venue
from app.database.pagination import paginate
from app.repositories.base import BaseRepository
from app.repositories.predicates import occupied_predicate


class EventsRepository(BaseRepository):
    async def management_membership(self, organization_id, user):
        return await self._session.scalar(
            select(Membership.id).where(
                Membership.organization_id == organization_id,
                Membership.user_id == user.id,
                Membership.role.in_(["OWNER", "MANAGER"]),
            )
        )

    async def organizer_id_for_user(self, user):
        return await self._session.scalar(select(Organizer.id).where(Organizer.user_id == user.id))

    async def occupied_seat_count(self, event, now):
        return await self._session.scalar(
            select(func.count())
            .select_from(Booking)
            .where(Booking.event_id == event.id, occupied_predicate(now))
        )

    async def venue_for_event(self, event):
        return await self._session.scalar(select(Venue).where(Venue.event_id == event.id))

    async def confirmed_guest_ids(self, event):
        return await self._session.scalars(
            select(Booking.user_id).where(Booking.event_id == event.id, Booking.state == "CONFIRMED")
        )

    async def organizer_for_event(self, event):
        return await self._session.scalar(select(Organizer).where(Organizer.user_id == event.owner_id))

    async def discover_page(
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
        *,
        actor_id,
        require_review,
    ):
        db = self._session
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
        if require_review:
            stmt = stmt.where(Organizer.review_status == "VERIFIED")
        if city:
            stmt = stmt.where(func.lower(Event.city) == city.lower())
        if category:
            stmt = stmt.where(Event.category == category)
        if theme:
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
                    stmt = stmt.where(Event.starts_at >= parsed if lower else Event.starts_at <= parsed)
        except ValueError:
            pass
        ordering = {"date": Event.starts_at, "newest": Event.created_at, "price": Event.ticket_price_paise}[
            sort
        ]
        from app.core.redis_cache import public_cache

        cacheable = pagination == "cursor" and page == 1 and (not cursor) and (not include_total)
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
                str(actor_id) if actor_id else None,
            ]
        )
        generation = public_cache.generation
        cached, epoch = await public_cache.get(cache_key) if cacheable else (None, None)
        rows = None
        if isinstance(cached, dict) and isinstance(cached.get("ids"), list):
            try:
                ids = [UUID(value) for value in cached["ids"]]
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
                actor=actor_id,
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
        return (rows, metadata)

    async def hosted_page(
        self, page: int, page_size: int, pagination="offset", cursor=None, include_total=False, *, actor_id
    ):
        db = self._session
        organizations = select(Membership.organization_id).where(
            Membership.user_id == actor_id, Membership.role.in_(["OWNER", "MANAGER"])
        )
        stmt = select(Event).where(
            or_(
                and_(Event.organization_id.is_(None), Event.owner_id == actor_id),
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
            actor=actor_id,
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )
        return (rows, metadata)
