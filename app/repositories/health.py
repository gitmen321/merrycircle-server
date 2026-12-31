"""Read-only schema probe using a short-lived pooled connection."""

from sqlalchemy import text

from app.database.connection import session_factory


class HealthRepository:
    async def schema_revision(self):
        async with session_factory()() as session:
            return await session.scalar(text("SELECT version_num FROM merrycircle.alembic_version"))
