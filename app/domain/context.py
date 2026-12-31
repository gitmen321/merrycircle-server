"""Request identity and application authorization, independent of HTTP transport."""

from dataclasses import dataclass

from app.core.errors import require
from app.database.models import Session, User


@dataclass
class Context:
    user: User | None
    session: Session | None
    kind: str

    def authenticated(self):
        require(self.user is not None, "SIGN_IN_REQUIRED", "Please sign in to continue.", 401)
        require(not self.user.suspended, "ACCOUNT_SUSPENDED", "Your account is suspended.", 403)
        require(
            self.kind == "web" and not self.user.is_admin, "USER_REQUIRED", "User access is required.", 403
        )
        return self.user

    def admin(self):
        user = self.user
        require(user is not None, "SIGN_IN_REQUIRED", "Please sign in to continue.", 401)
        require(
            user.is_admin and not user.suspended and self.kind == "admin",
            "ADMIN_REQUIRED",
            "Administrator access is required.",
            403,
        )
        return user
