import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.database.connection import session_factory

router = APIRouter()


@router.get("/health/live", tags=["Health"])
async def live():
    return {"status": "ok", "service": "MerryCircle"}


@router.get("/health/ready", tags=["Health"])
async def ready():
    try:
        async with asyncio.timeout(5), session_factory()() as db:
            revision = await db.scalar(text("SELECT version_num FROM merrycircle.alembic_version"))
            if revision != "0001":
                raise RuntimeError("MIGRATION_REQUIRED")
    except Exception:
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    return {"status": "ready"}
