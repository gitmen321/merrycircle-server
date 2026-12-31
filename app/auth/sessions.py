import secrets
from dataclasses import dataclass, field
from datetime import timedelta

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import digest
from app.core.errors import require
from app.database.models import Session, User
from app.repositories.base import BaseRepository


def kind_for(request: Request):
    # The client must never select an identity realm through a header.
    return "admin" if request.url.path.startswith("/api/v1/admin/") else "web"


def cookie_name(kind):
    return "mc_admin" if kind == "admin" else "mc_web"


@dataclass(frozen=True)
class SessionGrant:
    row: Session
    token: str = field(repr=False)
    max_age: int


async def issue_session(
    repository: BaseRepository | AsyncSession, kind: str, user: User | None = None, old: Session | None = None
):
    repository = BaseRepository.coerce(repository)
    require(kind in {"web", "admin"}, "INVALID_SESSION", "Sign-in is unavailable.", 403)
    require(
        user is None or user.is_admin == (kind == "admin"), "INVALID_SESSION", "Sign-in is unavailable.", 403
    )
    now = await repository.now()
    token = secrets.token_urlsafe(32)
    seconds = 8 * 3600 if kind == "admin" else 7 * 86400
    if user is None:
        seconds = 1800
    row = Session(
        token_hash=digest(token),
        csrf_token=secrets.token_urlsafe(32),
        kind=kind,
        user_id=user.id if user else None,
        expires_at=now + timedelta(seconds=seconds),
        pending_invitation_id=old.pending_invitation_id if old else None,
        mfa_version=user.admin_mfa_version if user and kind == "admin" else None,
    )
    if old:
        old.revoked = True
    repository.add(row)
    await repository.flush()
    return SessionGrant(row=row, token=token, max_age=seconds)
