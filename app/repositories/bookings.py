"Bookings persistence; shares the request transaction and never commits."

from uuid import UUID

from sqlalchemy import func, select

from app.database.connection import clock
from app.database.models import Booking, CheckIn, Event, Payment, Refund
from app.database.pagination import paginate
from app.repositories.base import BaseRepository
from app.repositories.predicates import occupied_predicate


class BookingsRepository(BaseRepository):
    async def lock_booking_payment(self, booking):
        return await self._session.scalar(
            select(Payment)
            .where(Payment.booking_id == booking.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def refund_for_payment(self, payment):
        return await self._session.scalar(select(Refund.id).where(Refund.payment_id == payment.id))

    async def active_booking_for_guest(self, event, user):
        return await self._session.scalar(
            select(Booking.id).where(
                Booking.event_id == event.id,
                Booking.user_id == user.id,
                Booking.state.in_(["HELD", "CONFIRMED"]),
            )
        )

    async def occupied_seat_count(self, event, now):
        return await self._session.scalar(
            select(func.count())
            .select_from(Booking)
            .where(Booking.event_id == event.id, occupied_predicate(now))
        )

    async def lock_booking(self, booking_id):
        return await self._session.scalar(
            select(Booking)
            .where(Booking.id == booking_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def check_in_exists(self, booking):
        return await self._session.scalar(select(CheckIn.id).where(CheckIn.booking_id == booking.id))

    async def lock_active_event_bookings(self, event):
        return await self._session.scalars(
            select(Booking)
            .where(Booking.event_id == event.id, Booking.state.in_(["HELD", "CONFIRMED"]))
            .order_by(Booking.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def check_in_for_booking(self, booking):
        return await self._session.scalar(select(CheckIn).where(CheckIn.booking_id == booking.id))

    async def bookings_page(
        self,
        period: str,
        page: int,
        page_size: int,
        pagination="offset",
        cursor=None,
        include_total=False,
        *,
        actor_id,
    ):
        db = self._session
        now = await clock(db)
        stmt = select(Booking).join(Event, Booking.event_id == Event.id).where(Booking.user_id == actor_id)
        if period == "past":
            stmt = stmt.where(Event.ends_at <= now)
        elif period == "upcoming":
            stmt = stmt.where(Event.ends_at > now)
        rows, metadata = await paginate(
            db,
            stmt,
            Booking,
            Booking.created_at,
            scope="my-bookings",
            filters=[period],
            actor=actor_id,
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )
        return (rows, metadata)

    async def attendees_page(
        self,
        event_id: UUID,
        search: str,
        page: int,
        page_size: int,
        pagination="offset",
        cursor=None,
        include_total=False,
        *,
        actor_id,
    ):
        db = self._session
        from app.database.models import User

        stmt = (
            select(Booking, User.display_name, CheckIn.created_at)
            .join(User, Booking.user_id == User.id)
            .outerjoin(CheckIn, CheckIn.booking_id == Booking.id)
            .where(Booking.event_id == event_id, Booking.state == "CONFIRMED")
        )
        if search:
            stmt = stmt.where(
                User.display_name.ilike(f"%{search}%") | Booking.display_reference.ilike(f"%{search}%")
            )
        rows, metadata = await paginate(
            db,
            stmt,
            Booking,
            Booking.created_at if pagination == "cursor" else User.display_name,
            scope="attendees:" + str(event_id),
            filters=[search],
            actor=actor_id,
            descending=pagination == "cursor",
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
            tuples=True,
            row_value=lambda row: row[0].created_at if pagination == "cursor" else row[1],
            row_id=lambda row: row[0].id,
        )
        return (rows, metadata)
