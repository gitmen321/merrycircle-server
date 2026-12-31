"""Opt-in provider interoperability test; creates and deletes one synthetic dev cover."""

import asyncio
import os
from pathlib import Path

import cloudinary.uploader
import httpx
import pytest

from app.integrations.cloudinary import credentials

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("LIVE_CLOUDINARY_SMOKE") != "true", reason="Opt in to one synthetic Cloudinary upload"
    ),
]


async def test_live_cloudinary_signed_upload_and_verified_completion(world):
    from uuid import uuid4

    response = await world["host"].post(
        "/api/v1/media/covers/upload-intents",
        json={"event_id": str(world["event"].id)},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 201, response.text
    intent = response.json()
    public_id = intent["parameters"]["public_id"]
    assert public_id.startswith("merrycircle_cover_")
    try:
        image = (Path(__file__).resolve().parents[2] / "merrycircle-frontend/packages/ui/assets/images/photo0.jpg").read_bytes()
        async with httpx.AsyncClient(timeout=30) as client:
            upload = await client.post(
                intent["upload_url"],
                data=intent["parameters"],
                files={"file": ("synthetic-cover.jpg", image, "image/jpeg")},
            )
        assert upload.status_code == 200, f"Cloudinary upload HTTP {upload.status_code}"
        assert upload.json()["public_id"] == public_id
        verified = await world["host"].post(f"/api/v1/media/covers/{intent['asset_id']}/complete")
        assert verified.status_code == 200, verified.text
        assert verified.json()["cover_is_illustration"] is False
        assert verified.json()["width"] > 0
    finally:
        await asyncio.to_thread(
            cloudinary.uploader.destroy,
            public_id,
            resource_type="image",
            type="upload",
            timeout=12,
            **credentials(),
        )
