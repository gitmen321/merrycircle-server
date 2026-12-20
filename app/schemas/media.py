from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class CoverUploadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID | None = None


class CoverUploadIntent(BaseModel):
    asset_id: UUID
    upload_url: str
    parameters: dict[str, str]
    expires_at: datetime
    max_bytes: int
    allowed_formats: list[str]


class CoverView(BaseModel):
    asset_id: UUID
    cover_url: str
    cover_srcset: str
    width: int
    height: int
    cover_is_illustration: bool = False
