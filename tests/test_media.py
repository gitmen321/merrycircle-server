from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError

from app.auth.dependencies import Context
from app.core.config import settings
from app.core.errors import DomainError
from app.integrations import cloudinary as provider
from app.repositories import base as repository_base
from app.schemas.api import EventDraft
from app.schemas.media import CoverUploadInput
from app.services import media


def test_upload_parameters_are_fixed_and_never_return_api_secret(monkeypatch):
    monkeypatch.setattr(settings(), "cloudinary_api_key", SecretStr("synthetic-key"))
    monkeypatch.setattr(settings(), "cloudinary_api_secret", SecretStr("synthetic-private-secret"))
    result = provider.upload_parameters("merrycircle_cover_test", 1234567890)
    assert result["overwrite"] == "false"
    assert result["allowed_formats"] == "jpg,jpeg,png,webp"
    assert result["signature"]
    assert "synthetic-private-secret" not in str(result)
    with pytest.raises(ValidationError):
        CoverUploadInput(public_id="not-controlled-by-user")
    with pytest.raises(ValidationError):
        EventDraft(cover_asset_id="https://untrusted.example/photo.jpg")


async def test_provider_failures_do_not_expose_credentials(monkeypatch):
    monkeypatch.setattr(provider, "credentials", lambda: {"api_secret": "private-value"})

    def fail(*args, **kwargs):
        raise RuntimeError("private-value")

    monkeypatch.setattr(provider.cloudinary.api, "resource", fail)
    with pytest.raises(DomainError) as error:
        await provider.resource("test")
    assert error.value.code == "COVER_VERIFY_FAILED"
    assert "private-value" not in error.value.message


async def test_only_ready_owned_or_same_event_assets_can_be_attached():
    user = SimpleNamespace(id=uuid4())
    event_id = uuid4()
    asset = SimpleNamespace(id=uuid4(), owner_id=uuid4(), event_id=None, state="READY")
    db = SimpleNamespace(scalar=AsyncMock(return_value=asset))
    with pytest.raises(DomainError) as error:
        await media.authorize_cover(db, str(asset.id), user, event_id)
    assert error.value.status == 403
    asset.event_id = event_id
    assert await media.authorize_cover(db, str(asset.id), user, event_id) is asset
    asset.state = "PENDING"
    with pytest.raises(DomainError) as error:
        await media.authorize_cover(db, str(asset.id), user, event_id)
    assert error.value.status == 422
    assert await media.authorize_cover(db, "photo0", user) is None


@pytest.mark.parametrize(
    "invalid",
    [
        {"bytes": 9 * 1024 * 1024},
        {"width": 10000, "height": 10000},
        {"pages": 2},
        {"format": "svg"},
        {"public_id": "another-photo"},
        {"resource_type": "video"},
    ],
)
async def test_finalization_rejects_invalid_provider_assets(monkeypatch, invalid):
    now = datetime.now(UTC)
    user = SimpleNamespace(id=uuid4(), suspended=False, is_admin=False)
    asset = SimpleNamespace(
        id=uuid4(),
        owner_id=user.id,
        event_id=None,
        state="PENDING",
        expires_at=now + timedelta(minutes=30),
        public_id="expected-photo",
    )
    db = SimpleNamespace(scalar=AsyncMock(return_value=asset), flush=AsyncMock())
    response = {
        "public_id": asset.public_id,
        "resource_type": "image",
        "type": "upload",
        "format": "jpg",
        "width": 800,
        "height": 600,
        "bytes": 10000,
        "version": 123,
        **invalid,
    }
    monkeypatch.setattr(repository_base, "clock", AsyncMock(return_value=now))
    monkeypatch.setattr(provider, "resource", AsyncMock(return_value=response))
    service = media.MediaService(db, Context(user, None, "web"))
    monkeypatch.setattr(service, "_authorize", AsyncMock(return_value=user))
    with pytest.raises(DomainError) as error:
        await service.complete(await service.prepare_completion(asset.id))
    assert error.value.code == "INVALID_COVER"
    assert asset.state == "PENDING"
    db.flush.assert_not_awaited()
