"Gifts persistence; shares the request transaction and never commits."

from sqlalchemy import func, select

from app.database.models import Assignment, Booking, Enrollment
from app.repositories.base import BaseRepository


class GiftsRepository(BaseRepository):
    async def enrollment_for_guest(self, event, user):
        return await self._session.scalar(
            select(Enrollment).where(Enrollment.event_id == event.id, Enrollment.user_id == user.id)
        )

    async def confirmed_booking_id(self, event, user):
        return await self._session.scalar(
            select(Booking.id).where(
                Booking.event_id == event.id, Booking.user_id == user.id, Booking.state == "CONFIRMED"
            )
        )

    async def active_enrollment_count(self, event):
        return await self._session.scalar(
            select(func.count())
            .select_from(Enrollment)
            .join(Booking, Booking.id == Enrollment.booking_id)
            .where(
                Enrollment.event_id == event.id, Enrollment.withdrawn.is_(False), Booking.state == "CONFIRMED"
            )
        )

    async def withdrawn_enrollment_count(self, event):
        return await self._session.scalar(
            select(func.count())
            .select_from(Enrollment)
            .where(Enrollment.event_id == event.id, Enrollment.withdrawn.is_(True))
        )

    async def confirmed_booking(self, event, user):
        return await self._session.scalar(
            select(Booking).where(
                Booking.event_id == event.id, Booking.user_id == user.id, Booking.state == "CONFIRMED"
            )
        )

    async def assignment_count(self, event):
        return await self._session.scalar(
            select(func.count()).select_from(Assignment).where(Assignment.event_id == event.id)
        )

    async def eligible_enrollments(self, event):
        return await self._session.scalars(
            select(Enrollment)
            .join(Booking, Enrollment.booking_id == Booking.id)
            .where(
                Enrollment.event_id == event.id, Enrollment.withdrawn.is_(False), Booking.state == "CONFIRMED"
            )
            .order_by(Enrollment.id)
        )

    async def assignment_for_giver(self, event, own):
        return await self._session.scalar(
            select(Assignment).where(Assignment.event_id == event.id, Assignment.giver_id == own.id)
        )
