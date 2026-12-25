from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import MetaData, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    metadata = MetaData(
        schema="merrycircle",
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        },
    )


@lru_cache
def session_factory():
    if not settings().database_url:
        raise RuntimeError("DATABASE_NOT_CONFIGURED")
    engine = create_async_engine(
        settings().database_url,
        pool_size=2,
        max_overflow=1,
        pool_timeout=5,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={
            "prepare_threshold": None,
            "connect_timeout": 8,
            "options": "-c statement_timeout=15000 -c lock_timeout=5000",
        },
    )
    from app.core.observability import track_slow_queries

    track_slow_queries(engine)
    return async_sessionmaker(engine, expire_on_commit=False)


@lru_cache
def rate_session_factory():
    # Independent one-connection pool avoids all request connections waiting on a counter connection.
    engine = create_async_engine(
        settings().database_url,
        pool_size=1,
        max_overflow=0,
        pool_timeout=5,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"prepare_threshold": None, "connect_timeout": 8},
    )
    return async_sessionmaker(engine, expire_on_commit=False)


async def database() -> AsyncIterator[AsyncSession]:
    async with session_factory()() as db:
        async with db.begin():
            yield db
        # Only after a successful commit. Rollbacks never invalidate successful reads.
        if db.info.get("invalidate_public_cache"):
            from app.core.redis_cache import public_cache

            await public_cache.invalidate()


async def clock(db: AsyncSession):
    return await db.scalar(select(func.clock_timestamp()))


DB = Annotated[AsyncSession, Depends(database, scope="function")]
