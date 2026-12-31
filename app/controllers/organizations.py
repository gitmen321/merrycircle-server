"""HTTP input/output adapter; business decisions stay in services."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.context import Context
from app.repositories.organizations import OrganizationsRepository
from app.schemas.api import MemberInput, MemberUpdate, OrganizationInput
from app.services.organizations import OrganizationsService


class OrganizationsController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.organizations_service = OrganizationsService(OrganizationsRepository(db), ctx)

    async def organizations(self):
        return await self.organizations_service.organizations()

    async def create_organization(self, data: OrganizationInput, idempotency_key: str | None = None):
        return await self.organizations_service.create_organization(
            data=data, idempotency_key=idempotency_key
        )

    async def organization_detail(self, org_id: str):
        return await self.organizations_service.organization_detail(org_id=org_id)

    async def update_organization(self, org_id: str, data: OrganizationInput):
        return await self.organizations_service.update_organization(org_id=org_id, data=data)

    async def add_member(self, org_id: str, data: MemberInput, idempotency_key: str | None = None):
        return await self.organizations_service.add_member(
            org_id=org_id, data=data, idempotency_key=idempotency_key
        )

    async def edit_member(
        self, org_id: str, member_id: str, data: MemberUpdate, idempotency_key: str | None = None
    ):
        return await self.organizations_service.edit_member(
            org_id=org_id, member_id=member_id, data=data, idempotency_key=idempotency_key
        )

    async def remove_member(self, org_id: str, member_id: str):
        return await self.organizations_service.remove_member(org_id=org_id, member_id=member_id)
