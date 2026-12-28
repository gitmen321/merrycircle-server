from fastapi import Request, Response
from sqlalchemy import func, select, update

from app.auth.accounts import distinct_password, lock_email
from app.auth.mfa import verify_factor
from app.auth.passwords import DUMMY_PASSWORD_HASH, digest, password_hash, password_valid
from app.auth.sessions import new_session
from app.core.client_identity import client_identity
from app.core.errors import require
from app.core.rate_limit import rate_limit
from app.database.connection import clock
from app.database.models import RecoveryToken, Session, User
from app.schemas.api import AdminLogin, Login, Recovery, Registration, Result, SessionView
from app.services.base import BaseService
from app.services.identity_helpers import user_view


class AuthService(BaseService):
    async def current_session(self, request: Request, response: Response):
        db = self.db
        ctx = self.ctx
        if ctx.session:
            row = ctx.session
        else:
            await rate_limit(f"session-issuance:{client_identity(request)}", 30, 60)
            row = await new_session(db, response, ctx.kind)
        return SessionView(
            user=user_view(ctx.user) if ctx.user else None,
            csrf_token=row.csrf_token,
            pending_invitation=bool(row.pending_invitation_id),
        )

    async def register(self, data: Registration, request: Request, response: Response):
        db = self.db
        ctx = self.ctx
        await rate_limit(f"registration:{client_identity(request)}", 5, 3600)
        email = str(data.email).lower()
        await lock_email(db, email)
        require(
            not await db.scalar(
                select(User.id).where(func.lower(User.email) == email, User.is_admin.is_(False))
            ),
            "REGISTRATION_UNAVAILABLE",
            "This address cannot be registered. Try sign-in or recovery.",
            409,
        )
        await distinct_password(db, email, data.password, admin=False)
        user = User(
            email=str(data.email).lower(),
            display_name=data.display_name,
            password_hash=await password_hash(data.password),
            adult_attested=True,
        )
        db.add(user)
        await db.flush()
        row = await new_session(db, response, "web", user, ctx.session)
        return SessionView(
            user=user_view(user),
            csrf_token=row.csrf_token,
            pending_invitation=bool(row.pending_invitation_id),
        )

    async def login(self, data: Login, request: Request, response: Response):
        require(self.ctx.kind == "web", "SIGN_IN_FAILED", "Check your sign-in details.", 401)
        return await self._login(data, request, response, admin=False)

    async def admin_login(self, data: AdminLogin, request: Request, response: Response):
        require(self.ctx.kind == "admin", "SIGN_IN_FAILED", "Check your sign-in details.", 401)
        return await self._login(data, request, response, admin=True)

    async def _login(self, data, request, response, *, admin):
        db = self.db
        ctx = self.ctx
        identity = client_identity(request)
        email = str(data.email).lower()
        # Count attempts before account lookup or Argon2 work, including successes.
        # Per-account+IP throttling avoids a five-attempt global account lockout.
        await rate_limit(f"login-ip:{identity}", 30, 900)
        await rate_limit(f"login-account-ip:{ctx.kind}:{email}:{identity}", 5, 900)
        user = await db.scalar(select(User).where(func.lower(User.email) == email, User.is_admin.is_(admin)))
        # Verify a real Argon2 hash even for unknown accounts to avoid a fast account oracle.
        stored = user.password_hash if user and user.password_hash else DUMMY_PASSWORD_HASH
        valid = await password_valid(stored, data.password)
        failure_message = (
            "Check your email, password and authentication code."
            if admin
            else "Check your email and password, or contact the pilot operator."
        )
        require(
            valid and user and user.password_hash and not user.suspended,
            "SIGN_IN_FAILED",
            failure_message,
            401,
        )
        user = await db.scalar(
            select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True)
        )
        require(
            user and not user.suspended and user.is_admin == admin and user.password_hash == stored,
            "SIGN_IN_FAILED",
            failure_message,
            401,
        )
        if admin:
            await rate_limit(f"admin-mfa:{user.id}", 10, 900)
            require(
                not (data.otp_code and data.recovery_code)
                and await verify_factor(db, user, data, await clock(db)),
                "SIGN_IN_FAILED",
                failure_message,
                401,
            )
        row = await new_session(db, response, ctx.kind, user, ctx.session)
        return SessionView(
            user=user_view(user),
            csrf_token=row.csrf_token,
            pending_invitation=bool(row.pending_invitation_id),
        )

    async def logout(self, response: Response):
        ctx = self.ctx
        if ctx.session:
            ctx.session.revoked = True
        response.delete_cookie("mc_admin" if ctx.kind == "admin" else "mc_web", path="/api/v1")

    async def complete_recovery(self, data: Recovery):
        db = self.db
        await rate_limit(f"recovery:{digest(data.token)}", 5, 1800)
        token = await db.scalar(select(RecoveryToken).where(RecoveryToken.token_hash == digest(data.token)))
        now = await clock(db)
        require(
            token and not token.used and token.expires_at > now,
            "RECOVERY_INVALID",
            "This recovery code is invalid or expired.",
            422,
        )
        user = await db.get(User, token.user_id)
        require(
            user and not user.is_admin, "RECOVERY_INVALID", "This recovery code is invalid or expired.", 422
        )
        await lock_email(db, user.email.lower())
        # Always acquire the account's advisory lock before a token-row lock.
        # Otherwise simultaneous resets using different valid tokens deadlock
        # when each transaction invalidates all of the account's other tokens.
        token = await db.scalar(
            select(RecoveryToken)
            .where(RecoveryToken.id == token.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        require(
            token and not token.used and token.expires_at > await clock(db),
            "RECOVERY_INVALID",
            "This recovery code is invalid or expired.",
            422,
        )
        user = await db.scalar(
            select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True)
        )
        await distinct_password(db, user.email.lower(), data.password, admin=False)
        require(not user.suspended, "ACCOUNT_SUSPENDED", "Contact the pilot operator.", 403)
        user.password_hash = await password_hash(data.password)
        token.used = True
        await db.execute(update(RecoveryToken).where(RecoveryToken.user_id == user.id).values(used=True))
        await db.execute(update(Session).where(Session.user_id == user.id).values(revoked=True))
        return Result(status="PASSWORD_RESET")
