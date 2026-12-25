import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select

from app.auth.passwords import digest
from app.auth.sessions import cookie_name, kind_for
from app.core.client_identity import client_identity
from app.core.config import settings
from app.core.errors import require
from app.core.rate_limit import rate_limit
from app.database.connection import DB, clock
from app.database.models import Session, User


@dataclass
class Context:
    user: User | None
    session: Session | None
    kind: str

    def authenticated(self):
        require(self.user is not None, "SIGN_IN_REQUIRED", "Please sign in to continue.", 401)
        require(not self.user.suspended, "ACCOUNT_SUSPENDED", "Your account is suspended.", 403)
        return self.user

    def admin(self):
        user = self.authenticated()
        require(
            user.is_admin and self.kind == "admin", "ADMIN_REQUIRED", "Administrator access is required.", 403
        )
        return user


async def context(request: Request, db: DB):
    kind = kind_for(request)
    token = request.cookies.get(cookie_name(kind))
    session = await db.scalar(select(Session).where(Session.token_hash == digest(token))) if token else None
    now = await clock(db)
    user = None
    if session:
        # User sessions keep their full seven-day absolute lifetime, including
        # inactivity. Administrative sessions retain their shorter idle limit.
        if (
            session.kind != kind
            or session.revoked
            or session.expires_at <= now
            or (kind == "admin" and session.last_seen_at + timedelta(minutes=30) <= now)
        ):
            session = None
        else:
            user = await db.get(User, session.user_id) if session.user_id else None
            if session.user_id and user is None:
                session = None
            elif user and user.suspended:
                require(False, "ACCOUNT_SUSPENDED", "Your account is suspended.", 403)
            if session and (kind == "admin" or session.last_seen_at <= now - timedelta(seconds=60)):
                session.last_seen_at = now
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        db.info["invalidate_public_cache"] = True
        require(
            request.headers.get("Origin") in settings().allowed_origins,
            "ORIGIN_DENIED",
            "This request origin is not allowed.",
            403,
        )
        supplied = request.headers.get("X-CSRF-Token", "")
        require(
            session and secrets.compare_digest(session.csrf_token, supplied),
            "CSRF_FAILED",
            "Refresh this page before trying again.",
            403,
        )
        if user:
            require(not user.suspended, "ACCOUNT_SUSPENDED", "Your account is suspended.", 403)
            await rate_limit(f"action:{user.id}", 60, 60)
        else:
            await rate_limit(f"anonymous-action:{session.id}", 30, 60)
    if request.method == "GET" and request.url.path != "/api/v1/auth/session":
        identity = str(user.id) if user else client_identity(request)
        await rate_limit(f"read:{kind}:{identity}", 300 if user else 120, 60)
    return Context(user, session, kind)


CTX = Annotated[Context, Depends(context)]
