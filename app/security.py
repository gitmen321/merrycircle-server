import asyncio
import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import clock, database, rate_session_factory
from .errors import require
from .models import RateBucket, Session, User

DB = Annotated[AsyncSession, Depends(database, scope="function")]
hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
hash_slots = asyncio.Semaphore(2)


def digest(value: str):
    return hashlib.sha256(value.encode()).hexdigest()


async def password_hash(password: str):
    async with hash_slots:
        return await asyncio.to_thread(hasher.hash, password)


async def password_valid(stored: str, password: str):
    try:
        async with hash_slots:
            return await asyncio.to_thread(hasher.verify, stored, password)
    except (VerificationError, InvalidHashError):
        return False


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


async def context(request: Request, db: DB):
    kind = kind_for(request)
    token = request.cookies.get(cookie_name(kind))
    session = await db.scalar(select(Session).where(Session.token_hash == digest(token))) if token else None
    now = await clock(db)
    user = None
    if session:
        idle = timedelta(minutes=30) if kind == "admin" else timedelta(hours=24)
        if (
            session.kind != kind
            or session.revoked
            or session.expires_at <= now
            or session.last_seen_at + idle <= now
        ):
            session = None
        else:
            user = await db.get(User, session.user_id) if session.user_id else None
            session.last_seen_at = now
    if request.method not in ("GET", "HEAD", "OPTIONS"):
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
    return Context(user, session, kind)


CTX = Annotated[Context, Depends(context)]


async def rate_limit(scope: str, limit: int, seconds: int):
    # Own transaction: failed login/validation must not roll back the attempt counter.
    async with rate_session_factory()() as db, db.begin():
        now = await clock(db)
        bucket = int(now.timestamp()) // seconds * seconds
        stmt = insert(RateBucket).values(key=digest(scope), bucket=bucket, count=1)
        stmt = stmt.on_conflict_do_update(
            index_elements=["key", "bucket"], set_={"count": RateBucket.count + 1}
        ).returning(RateBucket.count)
        count = await db.scalar(stmt)
    require(count <= limit, "RATE_LIMITED", "Too many attempts. Please try again later.", 429)
