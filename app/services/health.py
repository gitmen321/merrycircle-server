"""Readiness policy: the database must have a compatible committed schema."""

import asyncio
from functools import lru_cache
from pathlib import Path

from alembic.script import ScriptDirectory

from app.repositories.health import HealthRepository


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


class HealthService:
    def __init__(self, repository: HealthRepository):
        self.repository = repository

    async def is_ready(self) -> bool:
        try:
            async with asyncio.timeout(5):
                revision = await self.repository.schema_revision()
            return compatible_schema_revision(revision)
        except Exception:
            # Readiness is an availability probe, never a source of private errors.
            return False
