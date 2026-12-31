"Organizations persistence; shares the request transaction and never commits."

from sqlalchemy import select

from app.database.models import Membership, Organization, User
from app.repositories.base import BaseRepository


class OrganizationsRepository(BaseRepository):
    async def memberships_for_account(self, user):
        return await self._session.execute(
            select(Organization, Membership)
            .join(Membership, Organization.id == Membership.organization_id)
            .where(Membership.user_id == user.id)
        )

    async def active_user_by_email(self, data):
        return await self._session.scalar(
            select(User).where(
                User.email == str(data.email).lower(), User.suspended.is_(False), User.is_admin.is_(False)
            )
        )

    async def membership_for_account(self, o, target):
        return await self._session.scalar(
            select(Membership).where(Membership.organization_id == o.id, Membership.user_id == target.id)
        )

    async def organization_owners(self, o):
        return await self._session.scalars(
            select(Membership).where(Membership.organization_id == o.id, Membership.role == "OWNER")
        )
