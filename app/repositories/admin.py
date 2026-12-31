"Admin persistence; shares the request transaction and never commits."

from sqlalchemy import func, select, update

from app.database.connection import clock
from app.database.models import (
    Audit,
    Booking,
    Event,
    Job,
    Organization,
    Organizer,
    Payment,
    Refund,
    Report,
    Review,
    Session,
    User,
)
from app.database.pagination import paginate
from app.repositories.base import BaseRepository

DIRECTORIES = {
    "users": User,
    "organizers": Organizer,
    "organizations": Organization,
    "events": Event,
    "bookings": Booking,
    "reviews": Review,
    "reports": Report,
    "audit": Audit,
    "jobs": Job,
}


class AdminRepository(BaseRepository):
    async def organizer_accounts(self, rows):
        return await self._session.scalars(select(User).where(User.id.in_([r.user_id for r in rows])))

    async def booking_payment(self, row):
        return await self._session.scalar(select(Payment).where(Payment.booking_id == row.id))

    async def payment_refund(self, payment):
        return await self._session.scalar(select(Refund).where(Refund.payment_id == payment.id))

    async def lock_review(self, review_id):
        return await self._session.scalar(
            select(Review)
            .where(Review.id == review_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def lock_directory_record(self, model, record_id):
        return await self._session.scalar(
            select(model)
            .where(model.id == record_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def lock_owned_events(self, row):
        return await self._session.scalars(
            select(Event)
            .where(Event.owner_id == row.id)
            .order_by(Event.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def confirmed_guest_ids(self, event):
        return await self._session.scalars(
            select(Booking.user_id).where(Booking.event_id == event.id, Booking.state == "CONFIRMED")
        )

    async def revoke_account_sessions(self, row):
        return await self._session.execute(
            update(Session).where(Session.user_id == row.id).values(revoked=True)
        )

    async def directory_page(
        self,
        directory: str,
        search: str,
        status: str,
        city: str,
        sort: str,
        page: int,
        page_size: int,
        pagination="offset",
        cursor=None,
        include_total=False,
        *,
        actor_id,
    ):
        db = self._session
        model = DIRECTORIES[directory]
        stmt = select(model)
        if model is User:
            stmt = stmt.where(User.is_admin.is_(False))
        if status and model is Event:
            pass
        if search:
            from sqlalchemy import String, cast, or_

            columns = [
                getattr(model, n)
                for n in ["title", "display_name", "name", "display_reference", "action"]
                if hasattr(model, n)
            ]
            if model is Organizer:
                stmt = stmt.join(User, User.id == Organizer.user_id)
                columns.extend([User.display_name, cast(Organizer.user_id, String)])
            elif model is Review:
                columns.extend([Review.snapshot["display_name"].astext, cast(Review.organizer_id, String)])
            columns.append(cast(model.id, String))
            stmt = stmt.where(or_(*(column.ilike(f"%{search}%") for column in columns)))
        if city and hasattr(model, "city"):
            stmt = stmt.where(func.lower(model.city) == city.lower())
        status_column = next(
            (getattr(model, n) for n in ["state", "status", "review_status"] if hasattr(model, n)), None
        )
        if status and model is User:
            stmt = stmt.where(User.suspended.is_(status == "SUSPENDED"))
        elif status and model is Event and (status in {"PUBLISHED", "COMPLETED"}):
            from sqlalchemy import and_, or_

            now = await clock(db)
            stmt = stmt.where(
                and_(Event.status == "PUBLISHED", Event.ends_at > now)
                if status == "PUBLISHED"
                else or_(Event.status == "COMPLETED", and_(Event.status == "PUBLISHED", Event.ends_at <= now))
            )
        elif status and status_column is not None:
            stmt = stmt.where(status_column == status)
        rows, metadata = await paginate(
            db,
            stmt,
            model,
            model.created_at,
            scope="admin:" + directory,
            filters=[search, status, city.lower(), sort],
            actor=actor_id,
            descending=sort == "newest",
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )
        return (rows, metadata)
