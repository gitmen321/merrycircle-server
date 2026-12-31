"Invitations persistence; shares the request transaction and never commits."

from sqlalchemy import select

from app.auth.passwords import digest
from app.database.models import Event, Invitation, Redemption
from app.repositories.base import BaseRepository


class InvitationsRepository(BaseRepository):
    async def event_invitations(self, event_id):
        return await self._session.execute(
            select(Invitation, Redemption.id)
            .outerjoin(Redemption, Invitation.id == Redemption.invitation_id)
            .where(Invitation.event_id == event_id)
            .order_by(Invitation.created_at.desc())
        )

    async def lock_invitation(self, invitation_id):
        return await self._session.scalar(
            select(Invitation)
            .where(Invitation.id == invitation_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def redemption_exists(self, invitation_id):
        return await self._session.scalar(
            select(Redemption.id).where(Redemption.invitation_id == invitation_id)
        )

    async def invitation_by_token(self, data):
        return await self._session.scalar(
            select(Invitation).where(Invitation.token_hash == digest(data.token))
        )

    async def lock_invitation_event(self, initial):
        return await self._session.scalar(
            select(Event)
            .where(Event.id == initial.event_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def redemption_for_invitation(self, invitation):
        return await self._session.scalar(select(Redemption).where(Redemption.invitation_id == invitation.id))
