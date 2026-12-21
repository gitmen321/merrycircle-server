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
    scripts = ScriptDirectory(str(migrations))
    return next(
        revision.revision
        for revision in scripts.walk_revisions()
        if getattr(revision.module, "readiness_required", True)
    )


def compatible_schema_revision(revision):
    migrations = Path(__file__).resolve().parents[2] / "migrations"
    scripts = ScriptDirectory(str(migrations))
    for candidate in scripts.walk_revisions():
        if candidate.revision == revision:
            return True
        if candidate.revision == required_schema_revision():
            break
    return False


@router.get("/health/live", tags=["Health"])
async def live():
    return {"status": "ok", "service": "MerryCircle"}


@router.get("/health/ready", tags=["Health"])
async def ready():
    try:
        async with asyncio.timeout(5), session_factory()() as db:
            revision = await db.scalar(text("SELECT version_num FROM merrycircle.alembic_version"))
            if not compatible_schema_revision(revision):
                raise RuntimeError("MIGRATION_REQUIRED")
    except Exception:
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    return {"status": "ready"}
