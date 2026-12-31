"Identity Helpers persistence; shares the request transaction and never commits."

from sqlalchemy import select

from app.database.models import Membership, Organization, Review, User
from app.repositories.base import BaseRepository


class IdentityHelpersRepository(BaseRepository):
    async def organization_for_access(self, org_id, *, lock=False):
        statement = select(Organization).where(Organization.id == org_id)
        if lock:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        return await self._session.scalar(statement)

    async def latest_host_review(self, row):
        return await self._session.scalar(
            select(Review).where(Review.organizer_id == row.id).order_by(Review.created_at.desc()).limit(1)
        )

    async def membership_for_account(self, org_id, user):
        return await self._session.scalar(
            select(Membership).where(Membership.organization_id == org_id, Membership.user_id == user.id)
        )

    async def organization_members(self, organization):
        return await self._session.execute(
            select(Membership, User)
            .join(User, Membership.user_id == User.id)
            .where(Membership.organization_id == organization.id)
        )
