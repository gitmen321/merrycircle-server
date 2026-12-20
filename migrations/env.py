import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.database import models  # noqa: F401 - register all tables for Alembic metadata
from app.database.connection import Base

config = context.config
url = settings().migration_database_url or settings().database_url


def configure(connection):
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_schemas=True,
        version_table_schema="merrycircle",
        compare_type=True,
        include_name=lambda name, kind, parent: kind != "schema" or name == "merrycircle",
    )
    with context.begin_transaction():
        context.run_migrations()


async def online():
    engine = create_async_engine(
        url,
        poolclass=pool.NullPool,
        hide_parameters=True,
        connect_args={"connect_timeout": 8, "options": "-c lock_timeout=5000 -c statement_timeout=30000"},
    )
    async with engine.connect() as connection:
        await connection.run_sync(configure)
    await engine.dispose()


if context.is_offline_mode():
    context.configure(
        url=url or "postgresql+psycopg://",
        target_metadata=Base.metadata,
        literal_binds=True,
        include_schemas=True,
        version_table_schema="merrycircle",
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    import sys

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(online())
