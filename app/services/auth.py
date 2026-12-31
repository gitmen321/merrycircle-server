from app.auth.accounts import distinct_password, lock_email
from app.auth.mfa import verify_factor
from app.auth.passwords import DUMMY_PASSWORD_HASH, password_hash, password_valid
from app.auth.sessions import issue_session
from app.core.errors import require
from app.database.models import User
from app.repositories.auth import AuthRepository
from app.schemas.api import Recovery, Registration, Result, SessionView
from app.services.base import BaseService
from app.services.identity_helpers import user_view
from app.services.results import AuthenticationResult


class AuthService(BaseService):
    repository_type = AuthRepository
    repository: AuthRepository

    async def current_session(self):
        repository = self.repository
        ctx = self.ctx
        grant = None
        if ctx.session:
            row = ctx.session
        else:
            grant = await issue_session(repository, ctx.kind)
            row = grant.row
        return AuthenticationResult(
            SessionView(
                user=user_view(ctx.user) if ctx.user else None,
                csrf_token=row.csrf_token,
                pending_invitation=bool(row.pending_invitation_id),
            ),
            grant,
        )

    async def register(self, data: Registration):
        repository = self.repository
        ctx = self.ctx
        email = str(data.email).lower()
        await lock_email(repository, email)
        require(
            not await self.repository.user_email_exists(email),
            "REGISTRATION_UNAVAILABLE",
            "This address cannot be registered. Try sign-in or recovery.",
            409,
        )
        await distinct_password(repository, email, data.password, admin=False)
        user = User(
            email=str(data.email).lower(),
            display_name=data.display_name,
            password_hash=await password_hash(data.password),
            adult_attested=True,
        )
        repository.add(user)
        await repository.flush()
        grant = await issue_session(repository, "web", user, ctx.session)
        row = grant.row
        return AuthenticationResult(
            SessionView(
                user=user_view(user),
                csrf_token=row.csrf_token,
                pending_invitation=bool(row.pending_invitation_id),
            ),
            grant,
        )

    async def authenticate_password(self, data, *, admin):
        require(
            self.ctx.kind == ("admin" if admin else "web"),
            "SIGN_IN_FAILED",
            "Check your sign-in details.",
            401,
        )
        email = str(data.email).lower()
        user = await self.repository.account_by_email(admin, email)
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
        user = await self.repository.lock_account(user)
        require(
            user and not user.suspended and user.is_admin == admin and user.password_hash == stored,
            "SIGN_IN_FAILED",
            failure_message,
            401,
        )
        return user

    async def complete_login(self, user, data, *, admin):
        repository, ctx = self.repository, self.ctx
        if admin:
            require(
                not (data.otp_code and data.recovery_code)
                and await verify_factor(repository, user, data, await repository.now()),
                "SIGN_IN_FAILED",
                "Check your email, password and authentication code.",
                401,
            )
        grant = await issue_session(repository, ctx.kind, user, ctx.session)
        row = grant.row
        return AuthenticationResult(
            SessionView(
                user=user_view(user),
                csrf_token=row.csrf_token,
                pending_invitation=bool(row.pending_invitation_id),
            ),
            grant,
        )

    async def logout(self):
        ctx = self.ctx
        if ctx.session:
            ctx.session.revoked = True

    async def complete_recovery(self, data: Recovery):
        repository = self.repository
        token = await self.repository.recovery_by_token(data)
        now = await repository.now()
        require(
            token and not token.used and token.expires_at > now,
            "RECOVERY_INVALID",
            "This recovery code is invalid or expired.",
            422,
        )
        user = await repository.get(User, token.user_id)
        require(
            user and not user.is_admin, "RECOVERY_INVALID", "This recovery code is invalid or expired.", 422
        )
        await lock_email(repository, user.email.lower())
        # Always acquire the account's advisory lock before a token-row lock.
        # Otherwise simultaneous resets using different valid tokens deadlock
        # when each transaction invalidates all of the account's other tokens.
        token = await self.repository.lock_recovery(token)
        require(
            token and not token.used and token.expires_at > await repository.now(),
            "RECOVERY_INVALID",
            "This recovery code is invalid or expired.",
            422,
        )
        user = await self.repository.lock_account(user)
        await distinct_password(repository, user.email.lower(), data.password, admin=False)
        require(not user.suspended, "ACCOUNT_SUSPENDED", "Contact the pilot operator.", 403)
        user.password_hash = await password_hash(data.password)
        token.used = True
        await self.repository.consume_recovery_tokens(user)
        await self.repository.revoke_account_sessions(user)
        return Result(status="PASSWORD_RESET")
