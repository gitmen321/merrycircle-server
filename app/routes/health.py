import asyncio
from functools import lru_cache
from pathlib import Path

from alembic.script import ScriptDirectory
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.database.connection import session_factory

router = APIRouter()


@lru_cache(maxsize=1)
def required_schema_revision():
    # Resolve from committed migrations so a new migration cannot leave the
    # deployment health check pinned to an older revision.
    migrations = Path(__file__).resolve().parents[2] / "migrations"
    return ScriptDirectory(str(migrations)).get_current_head()


@router.get("/health/live", tags=["Health"])
async def live():
    return {"status": "ok", "service": "MerryCircle"}


@router.get("/health/ready", tags=["Health"])
async def ready():
    try:
        async with asyncio.timeout(5), session_factory()() as db:
            revision = await db.scalar(text("SELECT version_num FROM merrycircle.alembic_version"))
            if revision != required_schema_revision():
                raise RuntimeError("MIGRATION_REQUIRED")
    except Exception:
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    return {"status": "ready"}
