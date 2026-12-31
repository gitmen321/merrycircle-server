"""Authoritative attempt-budget storage with an independent transaction."""

from sqlalchemy import delete, select, tuple_
from sqlalchemy.dialects.postgresql import insert

from app.database.connection import clock
from app.database.models import RateBucket


class RateLimitRepository:
    def __init__(self, session_factory):
        self._factory = session_factory

    async def consume(self, key: str, seconds: int):
        # Deliberately independent from the request transaction. A rejected
        # operation must not roll back the attempt that led to its rejection.
        async with self._factory() as session, session.begin():
            now = await clock(session)
            bucket = int(now.timestamp()) // seconds * seconds
            statement = insert(RateBucket).values(key=key, bucket=bucket, count=1)
            statement = statement.on_conflict_do_update(
                index_elements=["key", "bucket"],
                set_={"count": RateBucket.count + 1},
            ).returning(RateBucket.count)
            count = await session.scalar(statement)
        return now, bucket, count

    async def cleanup(self, now):
        async with self._factory() as session, session.begin():
            old = (
                select(RateBucket.key, RateBucket.bucket)
                .where(RateBucket.bucket < int(now.timestamp()) - 2 * 86400)
                .limit(2000)
            )
            await session.execute(
                delete(RateBucket).where(tuple_(RateBucket.key, RateBucket.bucket).in_(old))
            )
