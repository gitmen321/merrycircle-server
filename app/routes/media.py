from uuid import UUID

from fastapi import APIRouter, Header, Response

from app.auth.dependencies import USER as CTX
from app.controllers.media import MediaController
from app.database.connection import DB
from app.schemas.media import CoverUploadInput, CoverUploadIntent, CoverView

router = APIRouter(prefix="/api/v1/media/covers", tags=["Cover images"])


@router.post("/upload-intents", response_model=CoverUploadIntent, status_code=201)
async def create_intent(
    data: CoverUploadInput, response: Response, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    return await MediaController(db, ctx).create_intent(
        data=data, response=response, idempotency_key=idempotency_key
    )


@router.post("/{asset_id}/complete", response_model=CoverView)
async def complete(asset_id: UUID, response: Response, db: DB, ctx: CTX):
    return await MediaController(db, ctx).complete(asset_id=asset_id, response=response)
