"""Application results; private session grants are adapted only by controllers."""

from dataclasses import dataclass, field

from app.auth.sessions import SessionGrant
from app.schemas.api import SessionView


@dataclass(frozen=True)
class AuthenticationResult:
    view: SessionView
    grant: SessionGrant | None = field(default=None, repr=False)
