import hmac
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select

from app.auth.passwords import digest
from app.core.config import settings
from app.core.errors import require
from app.database.connection import clock
from app.database.models import (
    Event,
    Invitation,
    Redemption,
)
from app.schemas.api import (
    InvitationInput,
    Result,
    TokenInput,
)
from app.services.base import BaseService
from app.services.shared import command, get_event


class InvitationsService(BaseService):
    async def invitations(self, event_id: UUID):
        db = self.db
        ctx = self.ctx
        await get_event(db, event_id, ctx.authenticated(), management=True)
        rows = (
            await db.execute(
                select(Invitation, Redemption.id)
                .outerjoin(Redemption, Invitation.id == Redemption.invitation_id)
                .where(Invitation.event_id == event_id)
                .order_by(Invitation.created_at.desc())
            )
        ).all()
        return {
            "items": [
                {"id": str(i.id), "expires_at": i.expires_at, "revoked": i.revoked, "redeemed": bool(r)}
                for i, r in rows
            ]
        }

    async def create_invitation(self, event_id: UUID, data: InvitationInput, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        require(
            len(settings().secret_key) >= 32,
            "CONFIGURATION_REQUIRED",
            "The operator must configure a strong secret key.",
            503,
        )

        def token_for(invitation):
            return hmac.new(
                settings().secret_key.encode(),
                b"invitation:" + invitation.id.bytes + event_id.bytes,
                "sha256",
            ).hexdigest()

        async def auth():
            await get_event(db, event_id, user, management=True)

        async def action():
            event = await get_event(db, event_id, user, management=True, lock=True)
            now = await clock(db)
            expires = data.expires_at or min(
                now + timedelta(days=7), event.booking_deadline or now + timedelta(days=7)
            )
            require(
                expires.tzinfo is not None and now < expires <= (event.booking_deadline or expires),
                "INVALID_EXPIRY",
                "Choose an expiry before booking closes.",
                422,
            )
            invitation = Invitation(id=uuid4(), event_id=event.id, expires_at=expires)
            invitation.token_hash = digest(token_for(invitation))
            db.add(invitation)
            await db.flush()
            return {"id": str(invitation.id)}

        result = await command(
            db,
            user,
            f"create-invitation:{event_id}",
            idempotency_key,
            data.model_dump(mode="json"),
            auth,
            action,
        )
        invitation = await db.get(Invitation, UUID(result["id"]))
        token = token_for(invitation)
        require(
            hmac.compare_digest(digest(token), invitation.token_hash),
            "INVITATION_KEY_ROTATED",
            "Create a new invitation after the operator's secret rotation.",
        )
        return {"id": str(invitation.id), "token": token, "expires_at": invitation.expires_at}

    async def revoke_invitation(self, invitation_id: UUID):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        invitation = await db.get(Invitation, invitation_id)
        require(invitation is not None)
        await get_event(db, invitation.event_id, user, management=True, lock=True)
        invitation = await db.scalar(
            select(Invitation)
            .where(Invitation.id == invitation_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        require(
            not await db.scalar(select(Redemption.id).where(Redemption.invitation_id == invitation_id)),
            "INVITATION_REDEEMED",
            "This invitation was already redeemed.",
        )
        invitation.revoked = True

    async def invitation_context(self, data: TokenInput):
        db = self.db
        ctx = self.ctx
        invitation = await db.scalar(select(Invitation).where(Invitation.token_hash == digest(data.token)))
        require(
            invitation and not invitation.revoked and invitation.expires_at > await clock(db),
            "INVITATION_INVALID",
            "This invitation is unavailable.",
            404,
        )
        ctx.session.pending_invitation_id = invitation.id
        return Result(status="INVITATION_READY")

    async def redeem_invitation(self, idempotency_key: str | None):
        db = self.db
        ctx = self.ctx
        user = ctx.authenticated()
        invitation_id = ctx.session.pending_invitation_id
        require(invitation_id, "INVITATION_REQUIRED", "Open your invitation link again.", 422)

        async def auth():
            require(ctx.session.user_id == user.id)

        async def action():
            initial = await db.get(Invitation, invitation_id)
            require(initial is not None)
            event = await db.scalar(
                select(Event)
                .where(Event.id == initial.event_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            invitation = await db.scalar(
                select(Invitation)
                .where(Invitation.id == invitation_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            existing = await db.scalar(select(Redemption).where(Redemption.invitation_id == invitation.id))
            if existing:
                require(
                    existing.user_id == user.id, "INVITATION_USED", "This invitation is unavailable.", 404
                )
            else:
                require(
                    not invitation.revoked and invitation.expires_at > await clock(db),
                    "INVITATION_INVALID",
                    "This invitation is unavailable.",
                    404,
                )
                require(
                    event.status == "PUBLISHED" and not event.suspended,
                    "EVENT_UNAVAILABLE",
                    "The gathering is unavailable.",
                )
                db.add(Redemption(invitation_id=invitation.id, event_id=event.id, user_id=user.id))
            return {"id": str(event.id), "status": "ACCESS_GRANTED"}

        return await command(db, user, f"redeem:{invitation_id}", idempotency_key, {}, auth, action)
