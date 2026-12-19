from sqlalchemy import select

from app.core.errors import require
from app.database.models import Organizer, Review, User
from app.schemas.api import OrganizerInput, Result
from app.services.base import BaseService
from app.services.identity_helpers import organizer_view
from app.services.shared import command


class OrganizersService(BaseService):
    async def my_organizer(self):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        row = await db.scalar(select(Organizer).where(Organizer.user_id == user.id))
        return await organizer_view(db, row) if row else None

    async def save_organizer(self, data: OrganizerInput):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        # User row serializes first-time profile creation and subsequent review submission.
        await db.scalar(
            select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True)
        )
        row = await db.scalar(select(Organizer).where(Organizer.user_id == user.id))
        if row is None:
            row = Organizer(user_id=user.id, **data.model_dump(mode="json"))
            db.add(row)
        else:
            require(
                row.review_status != "PENDING",
                "REVIEW_PENDING",
                "Wait for the current review before editing.",
            )
            for key, value in data.model_dump(mode="json").items():
                setattr(row, key, value)
        await db.flush()
        return await organizer_view(db, row)

    async def request_review(self, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            ctx.authenticated()

        async def action():
            await db.scalar(
                select(User)
                .where(User.id == user.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            row = await db.scalar(
                select(Organizer)
                .where(Organizer.user_id == user.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            require(row is not None)
            require(
                row.review_status not in ("PENDING", "VERIFIED"),
                "REVIEW_ALREADY_ACTIVE",
                "A review is pending or already approved.",
            )
            review = Review(
                organizer_id=row.id,
                snapshot={
                    "display_name": user.display_name,
                    "city": row.city,
                    "contact_email": row.contact_email,
                    "description": row.description,
                    "website": row.website,
                },
            )
            row.review_status = "PENDING"
            db.add(review)
            await db.flush()
            return Result(id=review.id, status="PENDING")

        result = await command(db, user, "organizer-review", idempotency_key, {}, auth, action)
        return result
