from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.api import Input


class GoogleConfig(BaseModel):
    enabled: bool
    client_id: str | None = None


class GoogleChallengeInput(Input):
    purpose: Literal["login", "link"] = "login"


class GoogleChallenge(BaseModel):
    nonce: str
    expires_at: datetime
    expires_in_seconds: int = 300


class GoogleLogin(Input):
    credential: Annotated[str, Field(min_length=1, max_length=8192)]
    adult_attested: bool = False
    display_name: Annotated[str | None, Field(max_length=80)] = None


class GoogleLink(Input):
    credential: Annotated[str, Field(min_length=1, max_length=8192)]
    password: Annotated[str, Field(min_length=1, max_length=128)]


class GoogleStatus(BaseModel):
    linked: bool
    has_password: bool
