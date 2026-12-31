"""HTTP input/output adapter; business decisions stay in services."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.context import Context
from app.repositories.invitations import InvitationsRepository
from app.schemas.api import TokenInput
from app.services.invitations import InvitationsService


class InvitationsController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.invitations_service = InvitationsService(InvitationsRepository(db), ctx)

    async def invitation_context(self, data: TokenInput):
        return await self.invitations_service.invitation_context(data=data)

    async def redeem_invitation(self, idempotency_key: str | None = None):
        return await self.invitations_service.redeem_invitation(idempotency_key=idempotency_key)
