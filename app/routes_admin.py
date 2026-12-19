from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Header, Query
from sqlalchemy import func, select

from .db import clock
from .errors import require
from .metrics import statistics
from .models import Audit, Booking, Event, Job, Notification, Organization, Organizer, Report, Review, User
from .routes_identity import user_view
from .schemas import Decision, NotificationView, PageResponse, ReadInput, Reason, Result, StatisticsView
from .security import CTX, DB
from .services import command, event_view, invalidate_holds, notify

router = APIRouter(prefix="/api/v1", tags=["Notifications and administration"])


@router.get("/notifications", response_model=PageResponse[NotificationView])
async def notifications(
    db: DB, ctx: CTX, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)
):
    user = ctx.authenticated()
    stmt = select(Notification).where(Notification.user_id == user.id)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (
        await db.scalars(
            stmt.order_by(Notification.created_at.desc(), Notification.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return {
        "items": [NotificationView.model_validate(n, from_attributes=True) for n in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.patch("/notifications/{notification_id}", response_model=NotificationView)
async def read_notification(notification_id: UUID, data: ReadInput, db: DB, ctx: CTX):
    user = ctx.authenticated()
    row = await db.get(Notification, notification_id)
    require(row and row.user_id == user.id)
    row.read = data.read
    return NotificationView.model_validate(row, from_attributes=True)


@router.get("/admin/statistics", response_model=StatisticsView)
@router.get("/admin/revenue", response_model=StatisticsView)
async def admin_statistics(
    db: DB, ctx: CTX, seed: str = "all", date_from: datetime | None = None, date_to: datetime | None = None
):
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


async def safe_record(db, kind, row):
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
        result["display_name"] = (await db.get(User, row.user_id)).display_name
        result["suspended"] = (await db.get(User, row.user_id)).suspended
    if kind == "events" and row.status == "PUBLISHED" and row.ends_at and row.ends_at <= await clock(db):
        result["status"] = "COMPLETED"
    if kind == "reviews":
        result["display_name"] = row.snapshot.get("display_name", "Organizer")
        result["city"] = row.snapshot.get("city", "")
        result["description"] = row.snapshot.get("description", "")
    return result


@router.get("/admin/{directory}")
async def directory_list(
    directory: str,
    db: DB,
    ctx: CTX,
    search: str = "",
    status: str = "",
    city: str = "",
    sort: str = "newest",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    ctx.admin()
    require(directory in DIRECTORIES)
    model = DIRECTORIES[directory]
    stmt = select(model)
    if search:
        columns = [
            getattr(model, n)
            for n in ["title", "display_name", "name", "display_reference", "action"]
            if hasattr(model, n)
        ]
        if columns:
            from sqlalchemy import or_

            stmt = stmt.where(or_(*(c.ilike(f"%{search}%") for c in columns)))
        else:
            from sqlalchemy import String, cast

            stmt = stmt.where(cast(model.id, String).ilike(f"%{search}%"))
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
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (
        await db.scalars(
            stmt.order_by(model.created_at.desc() if sort == "newest" else model.created_at, model.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return {
        "items": [await safe_record(db, directory, r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/admin/{directory}/{record_id}")
async def directory_detail(directory: str, record_id: UUID, db: DB, ctx: CTX):
    admin = ctx.admin()
    require(directory in DIRECTORIES)
    row = await db.get(DIRECTORIES[directory], record_id)
    require(row is not None)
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
        from .models import Payment, Refund

        payment = await db.scalar(select(Payment).where(Payment.booking_id == row.id))
        refund = await db.scalar(select(Refund).where(Refund.payment_id == payment.id)) if payment else None
        result.update(
            ticket_paise=row.ticket_paise,
            fee_paise=row.fee_paise,
            payment_status=payment.status if payment else None,
            refunded_paise=refund.amount_paise if refund else 0,
        )
    return result


@router.post("/admin/reviews/{review_id}/decision", response_model=Result)
async def review_decision(
    review_id: UUID, data: Decision, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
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
        require(review.state == "PENDING", "REVIEW_ALREADY_DECIDED", "This review already has a decision.")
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
                actor_id=admin.id, action=f"REVIEW_{data.decision}", target_id=review.id, reason=data.reason
            )
        )
        await notify(db, profile.user_id, "REVIEW_DECIDED", "/host/review", f"review:{review.id}")
        return {"id": str(review.id), "status": data.decision}

    return await command(db, admin, f"review:{review_id}", idempotency_key, data.model_dump(), auth, action)


@router.post("/admin/{directory}/{record_id}/{action_name}", response_model=Result)
async def moderate(
    directory: str,
    record_id: UUID,
    action_name: str,
    data: Reason,
    db: DB,
    ctx: CTX,
    idempotency_key: str | None = Header(None),
):
    admin = ctx.admin()
    require(directory in {"users", "events", "reports"} and action_name in {"suspend", "restore", "resolve"})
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

                from .models import Session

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
