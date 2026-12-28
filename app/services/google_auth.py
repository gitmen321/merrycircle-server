import secrets
from datetime import timedelta

from fastapi import Request, Response
from sqlalchemy import func, select

from app.auth.accounts import lock_email
from app.auth.google import verify_google_token
from app.auth.passwords import DUMMY_PASSWORD_HASH, digest, password_valid
from app.auth.sessions import new_session
from app.core.client_identity import client_identity
from app.core.config import settings
from app.core.errors import require
from app.core.rate_limit import rate_limit
from app.database.connection import clock
from app.database.models import GoogleIdentity, Session, User
from app.schemas.api import SessionView
from app.schemas.google_auth import GoogleChallenge, GoogleStatus
from app.services.base import BaseService
from app.services.identity_helpers import user_view


class GoogleAuthService(BaseService):
    def enabled(self):
        require(
            self.ctx.kind == "web" and bool(settings().google_client_id),
            "GOOGLE_NOT_CONFIGURED",
            "Google sign-in is not enabled yet.",
            503,
        )

    async def locked_session(self):
        row = await self.db.scalar(
            select(Session)
            .where(Session.id == self.ctx.session.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        now = await clock(self.db)
        require(
            row and row.kind == "web" and not row.revoked and row.expires_at > now,
            "GOOGLE_CHALLENGE_EXPIRED",
            "Refresh Google sign-in and try again.",
            401,
        )
        return row, now

    async def challenge(self, data, request: Request):
        self.enabled()
        if data.purpose == "link":
            self.ctx.authenticated()
        else:
            require(
                self.ctx.user is None,
                "ALREADY_SIGNED_IN",
                "Sign out before signing in to another account.",
                409,
            )
        await rate_limit(f"google-challenge:{client_identity(request)}", 30, 900)
        row, now = await self.locked_session()
        nonce = secrets.token_urlsafe(32)
        row.google_nonce_hash = digest(nonce)
        row.google_nonce_expires_at = now + timedelta(minutes=5)
        row.google_nonce_purpose = data.purpose
        return GoogleChallenge(nonce=nonce, expires_at=row.google_nonce_expires_at)

    async def consume_challenge(self, nonce, purpose):
        row, now = await self.locked_session()
        require(
            row.google_nonce_hash
            and row.google_nonce_expires_at
            and row.google_nonce_expires_at > now
            and row.google_nonce_purpose == purpose
            and secrets.compare_digest(row.google_nonce_hash, digest(nonce)),
            "GOOGLE_CHALLENGE_EXPIRED",
            "Refresh Google sign-in and try again.",
            401,
        )
        row.google_nonce_hash = row.google_nonce_expires_at = row.google_nonce_purpose = None
        return row

    async def login(self, data, request: Request, response: Response):
        self.enabled()
        require(
            self.ctx.user is None, "ALREADY_SIGNED_IN", "Sign out before signing in to another account.", 409
        )
        await rate_limit(f"login-ip:{client_identity(request)}", 30, 900)
        profile = await verify_google_token(data.credential)
        await rate_limit(f"google-account-ip:{profile.subject}:{client_identity(request)}", 5, 900)
        email = str(profile.email).lower()
        # Account/email locks precede session locks, matching password recovery.
        await lock_email(self.db, email)
        identity = await self.db.scalar(
            select(GoogleIdentity).where(GoogleIdentity.subject == profile.subject)
        )
        if identity:
            user = await self.db.scalar(
                select(User)
                .where(User.id == identity.user_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        else:
            existing = await self.db.scalar(
                select(User.id).where(func.lower(User.email) == email, User.is_admin.is_(False))
            )
            require(
                existing is None,
                "GOOGLE_LINK_REQUIRED",
                "An account already uses this email. Sign in with your password, then connect Google from your profile.",
                409,
            )
            require(
                data.adult_attested,
                "GOOGLE_SIGNUP_REQUIRED",
                "Create your account and confirm you are 18 or older to continue with Google.",
                409,
            )
            user = User(
                email=email,
                display_name=data.display_name or profile.name,
                password_hash=None,
                adult_attested=True,
                email_verified=profile.authoritative_email,
            )
            self.db.add(user)
            await self.db.flush()
            self.db.add(GoogleIdentity(user_id=user.id, subject=profile.subject))
        require(
            user and not user.is_admin and not user.suspended,
            "GOOGLE_SIGN_IN_FAILED",
            "Google sign-in could not be completed for this account.",
            401,
        )
        old = await self.consume_challenge(profile.nonce, "login")
        session = await new_session(self.db, response, "web", user, old)
        return SessionView(
            user=user_view(user),
            csrf_token=session.csrf_token,
            pending_invitation=bool(session.pending_invitation_id),
        )

    async def status(self):
        user = self.ctx.authenticated()
        linked = bool(
            await self.db.scalar(select(GoogleIdentity.id).where(GoogleIdentity.user_id == user.id))
        )
        return GoogleStatus(linked=linked, has_password=bool(user.password_hash))

    async def link(self, data, request: Request, response: Response):
        self.enabled()
        current = self.ctx.authenticated()
        await rate_limit(f"google-link:{current.id}", 5, 900)
        valid = await password_valid(current.password_hash or DUMMY_PASSWORD_HASH, data.password)
        require(
            current.password_hash and valid, "GOOGLE_LINK_FAILED", "Check your password and try again.", 401
        )
        stored = current.password_hash
        profile = await verify_google_token(data.credential)
        await lock_email(self.db, current.email.lower())
        user = await self.db.scalar(
            select(User)
            .where(User.id == current.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        require(
            user and not user.is_admin and not user.suspended and user.password_hash == stored,
            "GOOGLE_LINK_FAILED",
            "Google could not be connected. Please sign in again.",
            401,
        )
        require(
            str(profile.email).lower() == user.email.lower(),
            "GOOGLE_EMAIL_MISMATCH",
            "Choose the Google account with the same email as your MerryCircle account.",
            422,
        )
        other = await self.db.scalar(select(GoogleIdentity).where(GoogleIdentity.subject == profile.subject))
        own = await self.db.scalar(select(GoogleIdentity).where(GoogleIdentity.user_id == user.id))
        require(
            (other is None or other.user_id == user.id) and (own is None or own.subject == profile.subject),
            "GOOGLE_LINK_CONFLICT",
            "This Google account cannot be connected.",
            409,
        )
        old = await self.consume_challenge(profile.nonce, "link")
        if own is None:
            self.db.add(GoogleIdentity(user_id=user.id, subject=profile.subject))
        if profile.authoritative_email:
            user.email_verified = True
        session = await new_session(self.db, response, "web", user, old)
        return SessionView(
            user=user_view(user),
            csrf_token=session.csrf_token,
            pending_invitation=bool(session.pending_invitation_id),
        )
