"Small persistence boundary; domain repositories add named query operations."

from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.connection import clock


class BaseRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    @classmethod
    def coerce(cls, value: "BaseRepository | AsyncSession") -> Self:
        """Adapt a shared helper to its feature repository without a new session."""
        if isinstance(value, cls):
            return value
        return cls(value._session if isinstance(value, BaseRepository) else value)

    async def now(self):
        return await clock(self._session)

    async def get(self, model, identity, **options):
        return await self._session.get(model, identity, **options)

    def add(self, record):
        self._session.add(record)

    def add_all(self, records):
        self._session.add_all(records)

    async def flush(self):
        await self._session.flush()

    async def delete(self, record):
        await self._session.delete(record)
