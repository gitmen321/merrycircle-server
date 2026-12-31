from sqlalchemy import func, select

from app.database.connection import clock
from app.database.models import (
    Booking,
    CheckIn,
    Enrollment,
    Event,
    Membership,
    Organization,
    Organizer,
    Payment,
    Refund,
    Report,
    Review,
    User,
)
from app.repositories.base import BaseRepository


class MetricsRepository(BaseRepository):
    async def aggregate(self, event_id=None, seed="all", date_from=None, date_to=None):

        def period(model):
            return ([model.created_at >= date_from] if date_from else []) + (
                [model.created_at <= date_to] if date_to else []
            )

        async def count(model, *conditions):
            return await self._session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0

        now = await clock(self._session)
        event_scope = [Event.id == event_id] if event_id else []
        if seed == "demo":
            event_scope.append(Event.seed_batch.is_not(None))
        elif seed == "testers":
            event_scope.append(Event.seed_batch.is_(None))
        events = select(Event.id).where(*event_scope)
        bookings = select(Booking.id).where(Booking.event_id.in_(events), *period(Booking))
        payments = select(Payment.id).where(Payment.booking_id.in_(bookings))
        money = await self._session.scalar(
            select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(
                Payment.id.in_(payments), Payment.status.in_(["SUCCEEDED", "REFUNDED"])
            )
        )
        gross_fees = await self._session.scalar(
            select(func.coalesce(func.sum(Payment.fee_paise), 0)).where(
                Payment.id.in_(payments), Payment.status.in_(["SUCCEEDED", "REFUNDED"])
            )
        )
        fees = await self._session.scalar(
            select(func.coalesce(func.sum(Payment.fee_paise), 0)).where(
                Payment.id.in_(payments), Payment.status == "SUCCEEDED"
            )
        )
        refunds = await self._session.scalar(
            select(func.coalesce(func.sum(Refund.amount_paise), 0)).where(Refund.payment_id.in_(payments))
        )
        result = {
            "created_events": await count(Event, *event_scope, *period(Event)),
            "published_events": await count(
                Event, *event_scope, *period(Event), Event.status == "PUBLISHED", Event.ends_at > now
            ),
            "suspended_events": await count(Event, *event_scope, *period(Event), Event.suspended.is_(True)),
            "booking_attempts": await count(Booking, Booking.id.in_(bookings)),
            "confirmed_bookings": await count(
                Booking, Booking.id.in_(bookings), Booking.state == "CONFIRMED"
            ),
            "attendance": await count(CheckIn, CheckIn.booking_id.in_(bookings)),
            "gift_participants": await count(
                Enrollment,
                Enrollment.event_id.in_(events),
                Enrollment.withdrawn.is_(False),
                *period(Enrollment),
            ),
            "raw_money": money,
            "raw_gross_fees": gross_fees,
            "raw_fees": fees,
            "raw_refunds": refunds,
        }
        if event_id is not None:
            return result
        user_scope = (
            [User.seed_batch.is_not(None)]
            if seed == "demo"
            else [User.seed_batch.is_(None)]
            if seed == "testers"
            else []
        )
        users = select(User.id).where(*user_scope)
        profiles = select(Organizer.id).where(Organizer.user_id.in_(users))
        result.update(
            registered_users=await count(User, *user_scope, *period(User)),
            organizer_profiles=await count(Organizer, Organizer.user_id.in_(users), *period(Organizer)),
            organizations=await count(
                Organization, Organization.creator_id.in_(users), *period(Organization)
            ),
            organization_members=await count(Membership, Membership.user_id.in_(users), *period(Membership)),
            pending_reviews=await count(
                Review, Review.organizer_id.in_(profiles), Review.state == "PENDING", *period(Review)
            ),
            reviewed_organizers=await count(
                Organizer,
                Organizer.user_id.in_(users),
                Organizer.review_status == "VERIFIED",
                *period(Organizer),
            ),
            open_reports=await count(
                Report, Report.event_id.in_(events), Report.state == "OPEN", *period(Report)
            ),
        )
        return result
