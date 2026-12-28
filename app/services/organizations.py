from sqlalchemy import select

from app.core.errors import require
from app.database.models import Membership, Organization, User
from app.schemas.api import MemberInput, MemberUpdate, OrganizationInput
from app.services.base import BaseService
from app.services.identity_helpers import org_access, org_view
from app.services.shared import command


class OrganizationsService(BaseService):
    async def organizations(self):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        rows = (
            await db.execute(
                select(Organization, Membership)
                .join(Membership, Organization.id == Membership.organization_id)
                .where(Membership.user_id == user.id)
            )
        ).all()
        return {
            "items": [await org_view(db, o, m) for o, m in rows],
            "total": len(rows),
            "page": 1,
            "page_size": len(rows),
        }

    async def create_organization(self, data: OrganizationInput, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            ctx.authenticated()

        async def action():
            organization = Organization(creator_id=user.id, **data.model_dump())
            db.add(organization)
            await db.flush()
            membership = Membership(organization_id=organization.id, user_id=user.id, role="OWNER")
            db.add(membership)
            await db.flush()
            return {"id": str(organization.id)}

        result = await command(
            db, user, "create-organization", idempotency_key, data.model_dump(), auth, action
        )
        o, m = await org_access(db, result["id"], user)
        return await org_view(db, o, m)

    async def organization_detail(self, org_id: str):
        db = self.db
        ctx = self.ctx
        o, m = await org_access(db, org_id, ctx.authenticated())
        return await org_view(db, o, m)

    async def update_organization(self, org_id: str, data: OrganizationInput):
        db = self.db
        ctx = self.ctx
        o, m = await org_access(db, org_id, ctx.authenticated(), owner=True, lock=True)
        for key, value in data.model_dump().items():
            setattr(o, key, value)
        return await org_view(db, o, m)

    async def add_member(self, org_id: str, data: MemberInput, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await org_access(db, org_id, user, owner=True)

        async def action():
            o, m = await org_access(db, org_id, ctx.authenticated(), owner=True, lock=True)
            target = await db.scalar(
                select(User).where(User.email == str(data.email).lower(), User.suspended.is_(False), User.is_admin.is_(False))
            )
            require(target, "MEMBER_UNAVAILABLE", "This account cannot be added.", 422)
            existing = await db.scalar(
                select(Membership).where(Membership.organization_id == o.id, Membership.user_id == target.id)
            )
            if existing:
                require(
                    existing.role == data.role,
                    "MEMBER_EXISTS",
                    "This member already belongs. Edit their role instead.",
                )
            else:
                db.add(Membership(organization_id=o.id, user_id=target.id, role=data.role))
                await db.flush()
            return {"id": str(o.id)}

        await command(db, user, f"add-member:{org_id}", idempotency_key, data.model_dump(), auth, action)
        o, m = await org_access(db, org_id, user)
        return await org_view(db, o, m)

    async def edit_member(self, org_id: str, member_id: str, data: MemberUpdate, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await org_access(db, org_id, user, owner=True)

        async def action():
            o, m = await org_access(db, org_id, ctx.authenticated(), owner=True, lock=True)
            target = await db.get(Membership, member_id)
            require(target and target.organization_id == o.id)
            owners = (
                await db.scalars(
                    select(Membership).where(Membership.organization_id == o.id, Membership.role == "OWNER")
                )
            ).all()
            require(
                not (target.role == "OWNER" and data.role != "OWNER" and len(owners) == 1),
                "LAST_OWNER",
                "Transfer ownership before removing the last owner.",
            )
            target.role = data.role
            await db.flush()
            return {"id": str(o.id)}

        await command(
            db, user, f"edit-member:{org_id}:{member_id}", idempotency_key, data.model_dump(), auth, action
        )
        o, m = await org_access(db, org_id, user)
        return await org_view(db, o, m)

    async def remove_member(self, org_id: str, member_id: str):
        db = self.db
        ctx = self.ctx
        o, _ = await org_access(db, org_id, ctx.authenticated(), owner=True, lock=True)
        target = await db.get(Membership, member_id)
        require(target and target.organization_id == o.id)
        owners = (
            await db.scalars(
                select(Membership).where(Membership.organization_id == o.id, Membership.role == "OWNER")
            )
        ).all()
        require(target.role != "OWNER" or len(owners) > 1, "LAST_OWNER", "Transfer ownership first.")
        await db.delete(target)
