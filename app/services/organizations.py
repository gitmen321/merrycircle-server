from app.core.errors import require
from app.database.models import Membership, Organization
from app.repositories.organizations import OrganizationsRepository
from app.schemas.api import MemberInput, MemberUpdate, OrganizationInput
from app.services.base import BaseService
from app.services.identity_helpers import org_access, org_view
from app.services.shared import command


class OrganizationsService(BaseService):
    repository_type = OrganizationsRepository
    repository: OrganizationsRepository

    async def organizations(self):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()
        rows = (await self.repository.memberships_for_account(user)).all()
        return {
            "items": [await org_view(repository, o, m) for o, m in rows],
            "total": len(rows),
            "page": 1,
            "page_size": len(rows),
        }

    async def create_organization(self, data: OrganizationInput, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            ctx.authenticated()

        async def action():
            organization = Organization(creator_id=user.id, **data.model_dump())
            repository.add(organization)
            await repository.flush()
            membership = Membership(organization_id=organization.id, user_id=user.id, role="OWNER")
            repository.add(membership)
            await repository.flush()
            return {"id": str(organization.id)}

        result = await command(
            repository, user, "create-organization", idempotency_key, data.model_dump(), auth, action
        )
        o, m = await org_access(repository, result["id"], user)
        return await org_view(repository, o, m)

    async def organization_detail(self, org_id: str):
        repository = self.repository
        ctx = self.ctx
        o, m = await org_access(repository, org_id, ctx.authenticated())
        return await org_view(repository, o, m)

    async def update_organization(self, org_id: str, data: OrganizationInput):
        repository = self.repository
        ctx = self.ctx
        o, m = await org_access(repository, org_id, ctx.authenticated(), owner=True, lock=True)
        for key, value in data.model_dump().items():
            setattr(o, key, value)
        return await org_view(repository, o, m)

    async def add_member(self, org_id: str, data: MemberInput, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await org_access(repository, org_id, user, owner=True)

        async def action():
            o, m = await org_access(repository, org_id, ctx.authenticated(), owner=True, lock=True)
            target = await self.repository.active_user_by_email(data)
            require(target, "MEMBER_UNAVAILABLE", "This account cannot be added.", 422)
            existing = await self.repository.membership_for_account(o, target)
            if existing:
                require(
                    existing.role == data.role,
                    "MEMBER_EXISTS",
                    "This member already belongs. Edit their role instead.",
                )
            else:
                repository.add(Membership(organization_id=o.id, user_id=target.id, role=data.role))
                await repository.flush()
            return {"id": str(o.id)}

        await command(
            repository, user, f"add-member:{org_id}", idempotency_key, data.model_dump(), auth, action
        )
        o, m = await org_access(repository, org_id, user)
        return await org_view(repository, o, m)

    async def edit_member(self, org_id: str, member_id: str, data: MemberUpdate, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await org_access(repository, org_id, user, owner=True)

        async def action():
            o, m = await org_access(repository, org_id, ctx.authenticated(), owner=True, lock=True)
            target = await repository.get(Membership, member_id)
            require(target and target.organization_id == o.id)
            owners = (await self.repository.organization_owners(o)).all()
            require(
                not (target.role == "OWNER" and data.role != "OWNER" and len(owners) == 1),
                "LAST_OWNER",
                "Transfer ownership before removing the last owner.",
            )
            target.role = data.role
            await repository.flush()
            return {"id": str(o.id)}

        await command(
            repository,
            user,
            f"edit-member:{org_id}:{member_id}",
            idempotency_key,
            data.model_dump(),
            auth,
            action,
        )
        o, m = await org_access(repository, org_id, user)
        return await org_view(repository, o, m)

    async def remove_member(self, org_id: str, member_id: str):
        repository = self.repository
        ctx = self.ctx
        o, _ = await org_access(repository, org_id, ctx.authenticated(), owner=True, lock=True)
        target = await repository.get(Membership, member_id)
        require(target and target.organization_id == o.id)
        owners = (await self.repository.organization_owners(o)).all()
        require(target.role != "OWNER" or len(owners) > 1, "LAST_OWNER", "Transfer ownership first.")
        await repository.delete(target)
