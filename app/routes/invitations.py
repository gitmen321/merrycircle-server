from fastapi import APIRouter, Header

from app.auth.dependencies import CTX, USER
from app.controllers.invitations import InvitationsController
from app.database.connection import DB
from app.schemas.api import (
    Result,
    TokenInput,
)

router = APIRouter(prefix="/api/v1")


@router.post("/invitations/context", response_model=Result, tags=["Events and invitations"])
async def invitation_context(data: TokenInput, db: DB, ctx: CTX):
    return await InvitationsController(db, ctx).invitation_context(data=data)


@router.post("/invitations/redeem", response_model=Result, tags=["Events and invitations"])
async def redeem_invitation(db: DB, ctx: USER, idempotency_key: str | None = Header(None)):
    return await InvitationsController(db, ctx).redeem_invitation(idempotency_key=idempotency_key)
