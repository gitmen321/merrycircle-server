from uuid import UUID

from fastapi import APIRouter, Header, Response

from app.auth.dependencies import USER as CTX
from app.controllers.gifts import GiftsController
from app.database.connection import DB
from app.schemas.api import GiftStatusView, Preferences, RecipientView, Result

router = APIRouter(prefix="/api/v1")


@router.get("/events/{event_id}/gift-status", response_model=GiftStatusView, tags=["Private gift exchange"])
async def gift_status(event_id: UUID, db: DB, ctx: CTX, response: Response):
    return await GiftsController(db, ctx).gift_status(event_id=event_id, response=response)


@router.put("/events/{event_id}/gift-enrollment", response_model=Result, tags=["Private gift exchange"])
async def enroll(event_id: UUID, data: Preferences, db: DB, ctx: CTX):
    return await GiftsController(db, ctx).enroll(event_id=event_id, data=data)


@router.delete("/events/{event_id}/gift-enrollment", response_model=Result, tags=["Private gift exchange"])
async def leave(event_id: UUID, db: DB, ctx: CTX):
    return await GiftsController(db, ctx).leave(event_id=event_id)


@router.get("/events/{event_id}/my-recipient", response_model=RecipientView, tags=["Private gift exchange"])
async def recipient(event_id: UUID, db: DB, ctx: CTX, response: Response):
    return await GiftsController(db, ctx).recipient(event_id=event_id, response=response)


@router.post("/events/{event_id}/gift-withdrawal", response_model=Result, tags=["Private gift exchange"])
async def withdrawal(event_id: UUID, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    return await GiftsController(db, ctx).withdrawal(event_id=event_id, idempotency_key=idempotency_key)
