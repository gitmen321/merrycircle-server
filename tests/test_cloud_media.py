from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.database.models import CoverAsset
from app.integrations import cloudinary as provider

pytestmark = pytest.mark.integration


def key():
    return {"Idempotency-Key": str(uuid4())}


async def test_cover_upload_complete_attach_and_reload(world, monkeypatch):
    monkeypatch.setattr(
        provider, "credentials", lambda: {"api_key": "synthetic-key", "api_secret": "synthetic-secret"}
    )
    path = "/api/v1/media/covers/upload-intents"
    headers = key()
    request = {"event_id": str(world["event"].id)}
    first = await world["host"].post(path, json=request, headers=headers)
    assert first.status_code == 201, first.text
    assert "synthetic-secret" not in first.text
    assert "no-store" in first.headers["Cache-Control"]
    intent = first.json()
    replay = await world["host"].post(path, json=request, headers=headers)
    assert replay.json()["asset_id"] == intent["asset_id"]
    verify = AsyncMock(
        return_value={
            "public_id": intent["parameters"]["public_id"],
            "resource_type": "image",
            "type": "upload",
            "format": "jpg",
            "width": 800,
            "height": 600,
            "bytes": 100000,
            "version": 123456,
        }
    )
    monkeypatch.setattr(provider, "resource", verify)
    complete = f"/api/v1/media/covers/{intent['asset_id']}/complete"
    assert (await world["a"].post(complete)).status_code == 404
    assert (await world["host"].post(complete)).status_code == 200
    assert (await world["host"].post(complete)).status_code == 200
    assert verify.await_count == 1
    event_path = f"/api/v1/events/{world['event'].id}"
    saved = await world["host"].patch(
        event_path, json={"version": 1, "cover_asset_id": intent["asset_id"]}, headers=key()
    )
    assert saved.status_code == 200, saved.text
    loaded = (await world["a"].get(event_path)).json()
    assert loaded["cover_asset_id"] == intent["asset_id"]
    assert loaded["cover_is_illustration"] is False
    assert "res.cloudinary.com" in loaded["cover_url"]
    assert "synthetic-secret" not in str(loaded)


async def test_cover_permissions_pending_and_expired(world, monkeypatch):
    monkeypatch.setattr(
        provider, "credentials", lambda: {"api_key": "synthetic-key", "api_secret": "synthetic-secret"}
    )
    request = {"event_id": str(world["event"].id)}
    assert (
        await world["a"].post("/api/v1/media/covers/upload-intents", json=request, headers=key())
    ).status_code == 404
    asset_id = uuid4()
    async with world["factory"]() as db, db.begin():
        db.add(
            CoverAsset(
                id=asset_id,
                owner_id=world["users"][0].id,
                event_id=world["event"].id,
                public_id=f"test-{asset_id}",
                state="PENDING",
                expires_at=datetime.now(UTC) - timedelta(minutes=1),
            )
        )
    event_path = f"/api/v1/events/{world['event'].id}"
    pending = await world["host"].patch(
        event_path, json={"version": 1, "cover_asset_id": str(asset_id)}, headers=key()
    )
    assert pending.status_code == 422
    expired = await world["host"].post(f"/api/v1/media/covers/{asset_id}/complete")
    assert expired.status_code == 409
    async with world["factory"]() as db, db.begin():
        asset = await db.get(CoverAsset, asset_id)
        asset.owner_id = world["users"][1].id
        asset.event_id = None
        asset.state = "READY"
    forbidden = await world["host"].patch(
        event_path, json={"version": 1, "cover_asset_id": str(asset_id)}, headers=key()
    )
    assert forbidden.status_code == 403
