from datetime import timedelta
from uuid import UUID, uuid4

from app.core.config import settings
from app.core.errors import require
from app.database.models import CoverAsset
from app.integrations import cloudinary as provider
from app.repositories.media import MediaRepository
from app.schemas.media import CoverUploadInput, CoverUploadIntent, CoverView
from app.services.base import BaseService
from app.services.shared import command, get_event


def cover_view(asset):
    url, srcset = provider.delivery(asset.public_id, asset.provider_version)
    return CoverView(
        asset_id=asset.id, cover_url=url, cover_srcset=srcset, width=asset.width, height=asset.height
    )


async def authorize_cover(repository, reference, user, event_id=None):
    repository = MediaRepository.coerce(repository)
    if reference in {"photo0", "photo1", "photo2", "photo3"}:
        return None
    asset = await repository.lock_cover_by_reference(reference)
    require(
        asset and asset.state == "READY", "COVER_NOT_READY", "Upload and verify the cover before saving.", 422
    )
    require(
        (event_id is not None and asset.event_id == event_id)
        or (asset.owner_id == user.id and asset.event_id in {None, event_id}),
        "COVER_FORBIDDEN",
        "This photo cannot be attached to that gathering.",
        403,
    )
    return asset


class MediaService(BaseService):
    repository_type = MediaRepository
    repository: MediaRepository

    async def _authorize(self, event_id):
        user = self.ctx.authenticated()
        if event_id:
            event = await get_event(self.repository, event_id, user, management=True)
            require(event.status in {"DRAFT", "PUBLISHED"}, "EVENT_READ_ONLY", "This event is read-only.")
        else:
            require(
                await self.repository.organizer_id_for_user(user),
                "ORGANIZER_PROFILE_REQUIRED",
                "Create your organizer profile first.",
                403,
            )
        return user

    async def prepare_intent(self, event_id):
        user = await self._authorize(event_id)
        provider.credentials()
        return user

    async def create_intent(self, data: CoverUploadInput, idempotency_key, user):

        async def auth():
            await self._authorize(data.event_id)

        async def action():
            now = await self.repository.now()
            asset_id = uuid4()
            asset = CoverAsset(
                id=asset_id,
                owner_id=user.id,
                event_id=data.event_id,
                public_id=f"merrycircle_cover_{asset_id.hex}",
                expires_at=now + timedelta(hours=1),
            )
            self.repository.add(asset)
            await self.repository.flush()
            return {"asset_id": str(asset_id)}

        result = await command(
            self.repository,
            user,
            "cover-upload-intent",
            idempotency_key,
            data.model_dump(mode="json"),
            auth,
            action,
        )
        asset = await self.repository.get(CoverAsset, UUID(result["asset_id"]))
        require(
            asset.expires_at > await self.repository.now(),
            "COVER_UPLOAD_EXPIRED",
            "Choose the photo again to restart the upload.",
            409,
        )
        timestamp = int((asset.expires_at - timedelta(hours=1)).timestamp())
        return CoverUploadIntent(
            asset_id=asset.id,
            upload_url=f"https://api.cloudinary.com/v1_1/{settings().cloudinary_cloud_name}/image/upload",
            parameters=provider.upload_parameters(asset.public_id, timestamp),
            expires_at=asset.expires_at,
            max_bytes=provider.MAX_BYTES,
            allowed_formats=provider.FORMATS,
        )

    async def prepare_completion(self, asset_id: UUID):
        user = self.ctx.authenticated()
        asset = await self.repository.lock_cover(asset_id)
        require(asset and asset.owner_id == user.id, "RESOURCE_NOT_FOUND", "This upload is unavailable.", 404)
        await self._authorize(asset.event_id)
        if asset.state == "READY":
            return asset
        require(
            asset.expires_at > await self.repository.now(),
            "COVER_UPLOAD_EXPIRED",
            "Choose the photo again to restart the upload.",
            409,
        )
        return asset

    async def complete(self, asset):
        if asset.state == "READY":
            return cover_view(asset)
        result = await provider.resource(asset.public_id)
        width, height, size = result.get("width", 0), result.get("height", 0), result.get("bytes", 0)
        require(
            result.get("public_id") == asset.public_id
            and result.get("resource_type") == "image"
            and result.get("type") == "upload"
            and result.get("format") in provider.FORMATS
            and isinstance(width, int)
            and isinstance(height, int)
            and isinstance(size, int)
            and width > 0
            and height > 0
            and 0 < size <= provider.MAX_BYTES
            and width * height <= provider.MAX_PIXELS
            and result.get("pages", 1) == 1
            and isinstance(result.get("version"), int)
            and result["version"] > 0,
            "INVALID_COVER",
            "Choose a still JPEG, PNG or WebP photo up to 8 MB and 25 megapixels.",
            422,
        )
        asset.width, asset.height, asset.bytes = width, height, size
        asset.format, asset.provider_version, asset.state = result["format"], result["version"], "READY"
        await self.repository.flush()
        return cover_view(asset)
