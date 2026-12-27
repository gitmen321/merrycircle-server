from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select

from app.core.errors import require
from app.database.connection import clock
from app.database.models import (
    Audit,
    Booking,
    Event,
    Job,
    Organization,
    Organizer,
    Report,
    Review,
    User,
)
from app.database.pagination import paginate
from app.schemas.api import (
    Decision,
    Reason,
)
from app.services.base import BaseService
from app.services.identity_helpers import user_view
from app.services.metrics import statistics
from app.services.shared import command, event_view, invalidate_holds, notify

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


async def safe_record(db, kind, row, *, now=None, accounts=None):
    # Explicit administrative projections, never generic ORM serialization.
    result = {"id": str(row.id), "created_at": row.created_at}
    fields = {
        "users": ["display_name", "suspended"],
        "organizers": ["user_id", "city", "review_status"],
        "organizations": ["name", "city"],
        "events": ["title", "city", "status", "suspended", "theme", "owner_id"],
        "bookings": ["event_id", "user_id", "state", "display_reference", "total_paise"],
        "reviews": ["organizer_id", "state", "reason", "reviewed_at"],
        "reports": ["event_id", "category", "description", "state", "resolution"],
        "audit": ["actor_id", "action", "target_id", "reason"],
        "jobs": ["kind", "state", "attempts", "available_at", "last_error"],
    }
    for field in fields[kind]:
        result[field] = getattr(row, field)
    if kind == "organizers":
        account = accounts[row.user_id] if accounts is not None else await db.get(User, row.user_id)
        result["display_name"] = account.display_name
        result["suspended"] = account.suspended
    if (
        kind == "events"
        and row.status == "PUBLISHED"
        and row.ends_at
        and row.ends_at <= (now or await clock(db))
    ):
        result["status"] = "COMPLETED"
    if kind == "reviews":
        result["display_name"] = row.snapshot.get("display_name", "Organizer")
        result["city"] = row.snapshot.get("city", "")
        result["description"] = row.snapshot.get("description", "")
    return result


class AdminService(BaseService):
    async def admin_statistics(self, seed: str, date_from: datetime | None, date_to: datetime | None):
        db = self.db
        ctx = self.ctx
        ctx.admin()
        require(seed in {"all", "demo", "testers"}, "INVALID_FILTER", "Choose a valid data filter.", 422)
        require(
            all(value is None or value.tzinfo is not None for value in (date_from, date_to)),
            "INVALID_DATE",
            "Use timezone-aware dates.",
            422,
        )
        require(
            not (date_from and date_to and date_from > date_to),
            "INVALID_DATE",
            "From date must precede to date.",
            422,
        )
        return await statistics(db, seed=seed, date_from=date_from, date_to=date_to)

    async def directory_list(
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
    ):
        db = self.db
        ctx = self.ctx
        admin = ctx.admin()
        require(directory in DIRECTORIES)
        model = DIRECTORIES[directory]
        stmt = select(model)
        if model is User:
            stmt = stmt.where(User.is_admin.is_(False))
        if status and model is Event:
            require(
                status in {"DRAFT", "PUBLISHED", "COMPLETED", "CANCELLED"},
                "INVALID_STATUS",
                "Choose Draft, Published, Completed or Cancelled. Pending applies to host reviews, not events.",
                422,
            )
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
            require(status in {"ACTIVE", "SUSPENDED"}, "INVALID_STATUS", "Choose active or suspended.", 422)
            stmt = stmt.where(User.suspended.is_(status == "SUSPENDED"))
        elif status and model is Event and status in {"PUBLISHED", "COMPLETED"}:
            from sqlalchemy import and_, or_

            now = await clock(db)
            stmt = stmt.where(
                and_(Event.status == "PUBLISHED", Event.ends_at > now)
                if status == "PUBLISHED"
                else or_(Event.status == "COMPLETED", and_(Event.status == "PUBLISHED", Event.ends_at <= now))
            )
        elif status and status_column is not None:
            stmt = stmt.where(status_column == status)
        require(sort in {"newest", "oldest"}, "INVALID_SORT", "Choose newest or oldest.", 422)
        rows, metadata = await paginate(
            db,
            stmt,
            model,
            model.created_at,
            scope="admin:" + directory,
            filters=[search, status, city.lower(), sort],
            actor=admin.id,
            descending=sort == "newest",
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )
        now = await clock(db) if model is Event else None
        accounts = (
            {
                row.id: row
                for row in (
                    await db.scalars(select(User).where(User.id.in_([r.user_id for r in rows])))
                ).all()
            }
            if model is Organizer and rows
            else None
        )
        return {
            "items": [await safe_record(db, directory, r, now=now, accounts=accounts) for r in rows],
            **metadata,
        }

    async def directory_detail(self, directory: str, record_id: UUID):
        db = self.db
        ctx = self.ctx
        admin = ctx.admin()
        require(directory in DIRECTORIES)
        row = await db.get(DIRECTORIES[directory], record_id)
        require(row is not None)
        require(directory != "users" or not row.is_admin)
        result = await safe_record(db, directory, row)
        if directory == "events":
            db.add(
                Audit(
                    actor_id=admin.id,
                    action="PRIVATE_EVENT_INSPECTION",
                    target_id=row.id,
                    reason="Administrative event detail opened",
                )
            )
            result["event"] = await event_view(db, row, admin, admin_private=True)
        elif directory == "users":
            result["user"] = user_view(row)
        elif directory == "bookings":
            from app.database.models import Payment, Refund

            payment = await db.scalar(select(Payment).where(Payment.booking_id == row.id))
            refund = (
                await db.scalar(select(Refund).where(Refund.payment_id == payment.id)) if payment else None
            )
            result.update(
                ticket_paise=row.ticket_paise,
                fee_paise=row.fee_paise,
                payment_status=payment.status if payment else None,
                refunded_paise=refund.amount_paise if refund else 0,
            )
        return result

    async def review_decision(self, review_id: UUID, data: Decision, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        admin = ctx.admin()

        async def auth():
            ctx.admin()

        async def action():
            review = await db.scalar(
                select(Review)
                .where(Review.id == review_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            require(review is not None)
            require(
                review.state == "PENDING", "REVIEW_ALREADY_DECIDED", "This review already has a decision."
            )
            profile = await db.get(Organizer, review.organizer_id)
            review.state, review.reason, review.reviewer_id, review.reviewed_at = (
                data.decision,
                data.reason,
                admin.id,
                await clock(db),
            )
            profile.review_status = data.decision
            db.add(
                Audit(
                    actor_id=admin.id,
                    action=f"REVIEW_{data.decision}",
                    target_id=review.id,
                    reason=data.reason,
                )
            )
            await notify(db, profile.user_id, "REVIEW_DECIDED", "/host/review", f"review:{review.id}")
            return {"id": str(review.id), "status": data.decision}

        return await command(
            db, admin, f"review:{review_id}", idempotency_key, data.model_dump(), auth, action
        )

    async def moderate(
        self, directory: str, record_id: UUID, action_name: str, data: Reason, idempotency_key: str | None
    ):
        db = self.db
        ctx = self.ctx
        admin = ctx.admin()
        require(
            directory in {"users", "events", "reports"} and action_name in {"suspend", "restore", "resolve"}
        )
        require((directory == "reports") == (action_name == "resolve"))

        async def auth():
            ctx.admin()

        async def action():
            model = DIRECTORIES[directory]
            row = await db.scalar(
                select(model)
                .where(model.id == record_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            require(row is not None)
            require(directory != "users" or not row.is_admin)
            if directory == "reports":
                row.state, row.resolution = "RESOLVED", data.reason
            else:
                require(
                    not (directory == "users" and row.id == admin.id),
                    "SELF_SUSPENSION",
                    "Another administrator must moderate this account.",
                    422,
                )
                row.suspended = action_name == "suspend"
                events = (
                    [row]
                    if directory == "events"
                    else (
                        await db.scalars(
                            select(Event)
                            .where(Event.owner_id == row.id)
                            .order_by(Event.id)
                            .with_for_update()
                            .execution_options(populate_existing=True)
                        )
                    ).all()
                )
                for event in events:
                    event.version += 1
                    if row.suspended:
                        await invalidate_holds(db, event)
                    guests = (
                        await db.scalars(
                            select(Booking.user_id).where(
                                Booking.event_id == event.id, Booking.state == "CONFIRMED"
                            )
                        )
                    ).all()
                    for uid in guests:
                        await notify(
                            db,
                            uid,
                            "ACCESS_CHANGED",
                            f"/events/{event.id}",
                            f"access:{event.id}:{event.version}:{uid}",
                        )
                if directory == "users" and row.suspended:
                    from sqlalchemy import update

                    from app.database.models import Session

                    await db.execute(update(Session).where(Session.user_id == row.id).values(revoked=True))
            db.add(
                Audit(
                    actor_id=admin.id,
                    action=f"{directory.upper()}_{action_name.upper()}",
                    target_id=row.id,
                    reason=data.reason,
                )
            )
            return {"id": str(row.id), "status": action_name.upper()}

        return await command(
            db,
            admin,
            f"moderate:{directory}:{record_id}:{action_name}",
            idempotency_key,
            data.model_dump(),
            auth,
            action,
        )
