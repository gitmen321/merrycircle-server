from datetime import datetime
from uuid import UUID

from app.core.errors import require
from app.database.models import (
    Audit,
    Event,
    Organizer,
    User,
)
from app.repositories.admin import DIRECTORIES, AdminRepository
from app.schemas.api import (
    Decision,
    Reason,
)
from app.services.base import BaseService
from app.services.identity_helpers import user_view
from app.services.metrics import statistics
from app.services.shared import command, event_view, invalidate_holds, notify


async def safe_record(repository, kind, row, *, now=None, accounts=None):
    # Explicit administrative projections, never generic ORM serialization.
    repository = AdminRepository.coerce(repository)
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
        account = accounts[row.user_id] if accounts is not None else await repository.get(User, row.user_id)
        result["display_name"] = account.display_name
        result["suspended"] = account.suspended
    if (
        kind == "events"
        and row.status == "PUBLISHED"
        and row.ends_at
        and row.ends_at <= (now or await repository.now())
    ):
        result["status"] = "COMPLETED"
    if kind == "reviews":
        result["display_name"] = row.snapshot.get("display_name", "Organizer")
        result["city"] = row.snapshot.get("city", "")
        result["description"] = row.snapshot.get("description", "")
    return result


class AdminService(BaseService):
    repository_type = AdminRepository
    repository: AdminRepository

    async def admin_statistics(self, seed: str, date_from: datetime | None, date_to: datetime | None):
        repository = self.repository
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
        return await statistics(repository, seed=seed, date_from=date_from, date_to=date_to)

    async def directory_detail(self, directory: str, record_id: UUID):
        repository = self.repository
        ctx = self.ctx
        admin = ctx.admin()
        require(directory in DIRECTORIES)
        row = await repository.get(DIRECTORIES[directory], record_id)
        require(row is not None)
        require(directory != "users" or not row.is_admin)
        result = await safe_record(repository, directory, row)
        if directory == "events":
            repository.add(
                Audit(
                    actor_id=admin.id,
                    action="PRIVATE_EVENT_INSPECTION",
                    target_id=row.id,
                    reason="Administrative event detail opened",
                )
            )
            result["event"] = await event_view(repository, row, admin, admin_private=True)
        elif directory == "users":
            result["user"] = user_view(row)
        elif directory == "bookings":
            payment = await self.repository.booking_payment(row)
            refund = await self.repository.payment_refund(payment) if payment else None
            result.update(
                ticket_paise=row.ticket_paise,
                fee_paise=row.fee_paise,
                payment_status=payment.status if payment else None,
                refunded_paise=refund.amount_paise if refund else 0,
            )
        return result

    async def review_decision(self, review_id: UUID, data: Decision, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        admin = ctx.admin()

        async def auth():
            ctx.admin()

        async def action():
            review = await self.repository.lock_review(review_id)
            require(review is not None)
            require(
                review.state == "PENDING", "REVIEW_ALREADY_DECIDED", "This review already has a decision."
            )
            profile = await repository.get(Organizer, review.organizer_id)
            review.state, review.reason, review.reviewer_id, review.reviewed_at = (
                data.decision,
                data.reason,
                admin.id,
                await repository.now(),
            )
            profile.review_status = data.decision
            repository.add(
                Audit(
                    actor_id=admin.id,
                    action=f"REVIEW_{data.decision}",
                    target_id=review.id,
                    reason=data.reason,
                )
            )
            await notify(repository, profile.user_id, "REVIEW_DECIDED", "/host/review", f"review:{review.id}")
            return {"id": str(review.id), "status": data.decision}

        return await command(
            repository, admin, f"review:{review_id}", idempotency_key, data.model_dump(), auth, action
        )

    async def moderate(
        self, directory: str, record_id: UUID, action_name: str, data: Reason, idempotency_key: str | None
    ):
        repository = self.repository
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
            row = await self.repository.lock_directory_record(model, record_id)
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
                    [row] if directory == "events" else (await self.repository.lock_owned_events(row)).all()
                )
                for event in events:
                    event.version += 1
                    if row.suspended:
                        await invalidate_holds(repository, event)
                    guests = (await self.repository.confirmed_guest_ids(event)).all()
                    for uid in guests:
                        await notify(
                            repository,
                            uid,
                            "ACCESS_CHANGED",
                            f"/events/{event.id}",
                            f"access:{event.id}:{event.version}:{uid}",
                        )
                if directory == "users" and row.suspended:
                    await self.repository.revoke_account_sessions(row)
            repository.add(
                Audit(
                    actor_id=admin.id,
                    action=f"{directory.upper()}_{action_name.upper()}",
                    target_id=row.id,
                    reason=data.reason,
                )
            )
            return {"id": str(row.id), "status": action_name.upper()}

        return await command(
            repository,
            admin,
            f"moderate:{directory}:{record_id}:{action_name}",
            idempotency_key,
            data.model_dump(),
            auth,
            action,
        )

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
        repository = self.repository
        admin = self.ctx.admin()
        require(directory in DIRECTORIES)
        model = DIRECTORIES[directory]
        if status and model is Event:
            require(
                status in {"DRAFT", "PUBLISHED", "COMPLETED", "CANCELLED"},
                "INVALID_STATUS",
                "Choose Draft, Published, Completed or Cancelled. Pending applies to host reviews, not events.",
                422,
            )
        if status and model is User:
            require(status in {"ACTIVE", "SUSPENDED"}, "INVALID_STATUS", "Choose active or suspended.", 422)
        require(sort in {"newest", "oldest"}, "INVALID_SORT", "Choose newest or oldest.", 422)
        rows, metadata = await self.repository.directory_page(
            directory,
            search,
            status,
            city,
            sort,
            page,
            page_size,
            pagination,
            cursor,
            include_total,
            actor_id=admin.id,
        )
        now = await repository.now() if model is Event else None
        accounts = (
            {row.id: row for row in (await self.repository.organizer_accounts(rows)).all()}
            if model is Organizer and rows
            else None
        )
        return {
            "items": [await safe_record(repository, directory, r, now=now, accounts=accounts) for r in rows],
            **metadata,
        }
