import secrets
from datetime import timedelta

from app.auth.accounts import lock_email
from app.auth.passwords import DUMMY_PASSWORD_HASH, digest, password_valid
from app.auth.sessions import issue_session
from app.core.config import settings
from app.core.errors import require
from app.database.models import GoogleIdentity, User
from app.repositories.google_auth import GoogleAuthRepository
from app.schemas.api import SessionView
from app.schemas.google_auth import GoogleChallenge, GoogleStatus
from app.services.base import BaseService
from app.services.identity_helpers import user_view
from app.services.results import AuthenticationResult


class GoogleAuthService(BaseService):
    repository_type = GoogleAuthRepository
    repository: GoogleAuthRepository

    def enabled(self):
        require(
            self.ctx.kind == "web" and bool(settings().google_client_id),
            "GOOGLE_NOT_CONFIGURED",
            "Google sign-in is not enabled yet.",
            503,
        )

    async def locked_session(self):
        row = await self.repository.lock_challenge_session(self.ctx)
        now = await self.repository.now()
        require(
            row and row.kind == "web" and not row.revoked and row.expires_at > now,
            "GOOGLE_CHALLENGE_EXPIRED",
            "Refresh Google sign-in and try again.",
            401,
        )
        return row, now

    def validate_challenge(self, data):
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

    async def challenge(self, data):
        self.validate_challenge(data)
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

    def validate_login(self):
        self.enabled()
        require(
            self.ctx.user is None, "ALREADY_SIGNED_IN", "Sign out before signing in to another account.", 409
        )

    async def login(self, data, profile):
        self.validate_login()
        email = str(profile.email).lower()
        # Account/email locks precede session locks, matching password recovery.
        await lock_email(self.repository, email)
        identity = await self.repository.identity_by_subject(profile)
        if identity:
            user = await self.repository.lock_identity_account(identity)
        else:
            existing = await self.repository.user_email_exists(email)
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
            self.repository.add(user)
            await self.repository.flush()
            self.repository.add(GoogleIdentity(user_id=user.id, subject=profile.subject))
        require(
            user and not user.is_admin and not user.suspended,
            "GOOGLE_SIGN_IN_FAILED",
            "Google sign-in could not be completed for this account.",
            401,
        )
        old = await self.consume_challenge(profile.nonce, "login")
        grant = await issue_session(self.repository, "web", user, old)
        session = grant.row
        return AuthenticationResult(
            SessionView(
                user=user_view(user),
                csrf_token=session.csrf_token,
                pending_invitation=bool(session.pending_invitation_id),
            ),
            grant,
        )

    async def status(self):
        user = self.ctx.authenticated()
        linked = bool(await self.repository.linked_identity_id(user))
        return GoogleStatus(linked=linked, has_password=bool(user.password_hash))

    async def confirm_link_password(self, password):
        self.enabled()
        current = self.ctx.authenticated()
        valid = await password_valid(current.password_hash or DUMMY_PASSWORD_HASH, password)
        require(
            current.password_hash and valid, "GOOGLE_LINK_FAILED", "Check your password and try again.", 401
        )
        return current.password_hash

    async def link(self, data, profile, stored):
        self.enabled()
        current = self.ctx.authenticated()
        await lock_email(self.repository, current.email.lower())
        user = await self.repository.lock_link_account(current)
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
        other = await self.repository.identity_by_subject(profile)
        own = await self.repository.identity_for_account(user)
        require(
            (other is None or other.user_id == user.id) and (own is None or own.subject == profile.subject),
            "GOOGLE_LINK_CONFLICT",
            "This Google account cannot be connected.",
            409,
        )
        old = await self.consume_challenge(profile.nonce, "link")
        if own is None:
            self.repository.add(GoogleIdentity(user_id=user.id, subject=profile.subject))
        if profile.authoritative_email:
            user.email_verified = True
        grant = await issue_session(self.repository, "web", user, old)
        session = grant.row
        return AuthenticationResult(
            SessionView(
                user=user_view(user),
                csrf_token=session.csrf_token,
                pending_invitation=bool(session.pending_invitation_id),
            ),
            grant,
        )
