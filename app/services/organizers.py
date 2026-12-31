from app.core.errors import require
from app.database.models import Organizer, Review
from app.repositories.organizers import OrganizersRepository
from app.schemas.api import OrganizerInput, Result
from app.services.base import BaseService
from app.services.identity_helpers import organizer_view
from app.services.shared import command


class OrganizersService(BaseService):
    repository_type = OrganizersRepository
    repository: OrganizersRepository

    async def my_organizer(self):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()
        row = await self.repository.profile_for_account(user)
        return await organizer_view(repository, row) if row else None

    async def save_organizer(self, data: OrganizerInput):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()
        # User row serializes first-time profile creation and subsequent review submission.
        await self.repository.lock_account(user)
        row = await self.repository.profile_for_account(user)
        if row is None:
            row = Organizer(user_id=user.id, **data.model_dump(mode="json"))
            repository.add(row)
        else:
            require(
                row.review_status != "PENDING",
                "REVIEW_PENDING",
                "Wait for the current review before editing.",
            )
            for key, value in data.model_dump(mode="json").items():
                setattr(row, key, value)
        await repository.flush()
        return await organizer_view(repository, row)

    async def request_review(self, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            ctx.authenticated()

        async def action():
            await self.repository.lock_account(user)
            row = await self.repository.lock_profile(user)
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
            repository.add(review)
            await repository.flush()
            return Result(id=review.id, status="PENDING")

        result = await command(repository, user, "organizer-review", idempotency_key, {}, auth, action)
        return result
