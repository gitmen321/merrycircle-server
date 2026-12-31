import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request

from app.auth.passwords import digest
from app.auth.sessions import cookie_name, kind_for
from app.core.client_identity import client_identity
from app.core.config import settings
from app.core.errors import require
from app.core.rate_limit import rate_limit
from app.database.connection import DB
from app.database.models import User
from app.domain.context import Context as Context
from app.repositories.identity import IdentityRepository


async def context(request: Request, db: DB):
    kind = kind_for(request)
    token = request.cookies.get(cookie_name(kind))
    repository = IdentityRepository(db)
    session = await repository.session_by_digest(digest(token)) if token else None
    now = await repository.now()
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
            user = await repository.get(User, session.user_id) if session.user_id else None
            if session.user_id and user is None:
                session = None
            elif user and user.suspended:
                require(False, "ACCOUNT_SUSPENDED", "Your account is suspended.", 403)
            if user and (
                user.is_admin != (kind == "admin")
                or (
                    kind == "admin"
                    and (
                        not user.admin_mfa_secret
                        or user.admin_mfa_last_step < 0
                        or session.mfa_version != user.admin_mfa_version
                    )
                )
            ):
                session, user = None, None
            # Avoid taking the web session's row lock before account locks on
            # authentication POSTs. User sessions have no idle-expiry rule.
            if session and (
                kind == "admin"
                or (request.method == "GET" and session.last_seen_at <= now - timedelta(seconds=60))
            ):
                session.last_seen_at = now
    origins = settings().admin_allowed_origins if kind == "admin" else settings().allowed_origins
    # A header may be forged by non-browser clients, but never grants authority.
    # Browsers additionally cannot use a session from the other app's origin.
    origin = request.headers.get("Origin")
    if origin:
        require(origin in origins, "ORIGIN_DENIED", "This request origin is not allowed.", 403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        db.info["invalidate_public_cache"] = True
        require(
            origin in origins,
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
    if request.method == "GET" and request.url.path not in {
        "/api/v1/auth/session",
        "/api/v1/admin/auth/session",
    }:
        identity = str(user.id) if user else client_identity(request)
        await rate_limit(f"read:{kind}:{identity}", 300 if user else 120, 60)
    return Context(user, session, kind)


CTX = Annotated[Context, Depends(context)]


def user_context(ctx: CTX):
    ctx.authenticated()
    return ctx


def admin_context(ctx: CTX):
    ctx.admin()
    return ctx


USER = Annotated[Context, Depends(user_context)]
ADMIN = Annotated[Context, Depends(admin_context)]
