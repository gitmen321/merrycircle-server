"Media persistence; shares the request transaction and never commits."

from uuid import UUID

from sqlalchemy import select

from app.database.models import CoverAsset, Organizer
from app.repositories.base import BaseRepository


class MediaRepository(BaseRepository):
    async def lock_cover_by_reference(self, reference):
        return await self._session.scalar(
            select(CoverAsset).where(CoverAsset.id == UUID(reference)).with_for_update()
        )

    async def organizer_id_for_user(self, user):
        return await self._session.scalar(select(Organizer.id).where(Organizer.user_id == user.id))

    async def lock_cover(self, asset_id):
        return await self._session.scalar(
            select(CoverAsset).where(CoverAsset.id == asset_id).with_for_update()
        )
