"""Named attempt budgets. Algorithms/storage remain in core.rate_limit."""

from app.auth.passwords import digest
from app.core.rate_limit import rate_limit


class AuthRatePolicy:
    @staticmethod
    async def session(identity: str):
        await rate_limit(f"session-issuance:{identity}", 30, 60)

    @staticmethod
    async def register(identity: str):
        await rate_limit(f"registration:{identity}", 5, 3600)

    @staticmethod
    async def password_login(identity: str, kind: str, email: str):
        await rate_limit(f"login-ip:{identity}", 30, 900)
        await rate_limit(f"login-account-ip:{kind}:{email.lower()}:{identity}", 5, 900)

    @staticmethod
    async def admin_factor(user_id):
        await rate_limit(f"admin-mfa:{user_id}", 10, 900)

    @staticmethod
    async def recovery(identity: str, token: str):
        await rate_limit(f"recovery-ip:{identity}", 10, 1800)
        await rate_limit(f"recovery:{digest(token)}", 5, 1800)

    @staticmethod
    async def google_challenge(identity: str):
        await rate_limit(f"google-challenge:{identity}", 30, 900)

    @staticmethod
    async def google_login(identity: str):
        await rate_limit(f"login-ip:{identity}", 30, 900)

    @staticmethod
    async def google_subject(identity: str, subject: str):
        await rate_limit(f"google-account-ip:{subject}:{identity}", 5, 900)

    @staticmethod
    async def google_link(user_id):
        await rate_limit(f"google-link:{user_id}", 5, 900)


class MediaRatePolicy:
    @staticmethod
    async def upload(user_id):
        await rate_limit(f"cover-upload:{user_id}", 10, 3600)

    @staticmethod
    async def verify(user_id):
        await rate_limit(f"cover-verify:{user_id}", 30, 3600)
