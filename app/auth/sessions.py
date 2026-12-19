import secrets
from datetime import timedelta

from fastapi import Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import digest
from app.core.config import settings
from app.database.connection import clock
from app.database.models import Session, User


def kind_for(request: Request):
    return (
        "admin"
        if request.url.path.startswith("/api/v1/admin") or request.headers.get("X-MerryCircle-App") == "admin"
        else "web"
    )


def cookie_name(kind):
    return "mc_admin" if kind == "admin" else "mc_web"


async def new_session(
    db: AsyncSession, response: Response, kind: str, user: User | None = None, old: Session | None = None
):
    now = await clock(db)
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
    )
    if old:
        old.revoked = True
    db.add(row)
    await db.flush()
    response.set_cookie(
        cookie_name(kind),
        token,
        httponly=True,
        secure=settings().cookie_secure,
        samesite="lax",
        max_age=seconds,
        path="/api/v1",
    )
    return row
