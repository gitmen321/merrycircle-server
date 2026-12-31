"""HTTP cookie adaptation; session issuing itself does not know about HTTP."""

from fastapi import Response

from app.auth.sessions import SessionGrant, cookie_name
from app.core.config import settings


def attach_session(response: Response, grant: SessionGrant | None):
    if grant is None:
        return
    response.set_cookie(
        cookie_name(grant.row.kind),
        grant.token,
        httponly=True,
        secure=settings().cookie_secure,
        samesite="lax",
        max_age=grant.max_age,
        path="/api/v1",
    )


def clear_session(response: Response, kind: str):
    response.delete_cookie(cookie_name(kind), path="/api/v1")
