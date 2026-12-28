"""Verify Google's identity proof; application authentication still uses sessions."""

import asyncio
from typing import Annotated

import cachecontrol
import requests
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from pydantic import BaseModel, EmailStr, Field, ValidationError

from app.core.config import settings
from app.core.errors import DomainError

verify_slots = asyncio.Semaphore(1)
_transport = None


class GoogleProfile(BaseModel):
    subject: Annotated[str, Field(min_length=1, max_length=255)]
    email: EmailStr
    name: str
    nonce: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{32,128}$")]
    authoritative_email: bool


def _request(url, method="GET", body=None, headers=None, timeout=5, **kwargs):
    global _transport
    # Only public signing certificates are cached. No ID tokens or private data.
    # A single verification slot also serializes access to the requests session.
    if _transport is None:
        _transport = GoogleRequest(session=cachecontrol.CacheControl(requests.Session()))
    return _transport(url=url, method=method, body=body, headers=headers, timeout=min(timeout, 5), **kwargs)


def _verify(credential, audience):
    try:
        claims = id_token.verify_oauth2_token(
            credential, _request, audience=audience, clock_skew_in_seconds=30
        )
        if claims.get("azp", audience) != audience:
            raise ValueError("Wrong authorized party")
        if claims.get("email_verified") is not True:
            raise ValueError("Unverified email")
        email = str(claims.get("email", "")).lower()
        # Google is not the current mailbox authority for arbitrary third-party
        # addresses without a Workspace domain. Never auto-link by email.
        authoritative = email.endswith("@gmail.com") or bool(claims.get("hd"))
        return GoogleProfile(
            subject=claims["sub"],
            email=email,
            name=str(claims.get("name") or "MerryCircle guest").strip()[:80],
            nonce=claims["nonce"],
            authoritative_email=authoritative,
        )
    except TransportError:
        raise DomainError(
            "GOOGLE_UNAVAILABLE",
            "Google sign-in is temporarily unavailable. Use email and password or try again.",
            503,
        ) from None
    except (GoogleAuthError, ValueError, KeyError, TypeError, ValidationError):
        raise DomainError(
            "GOOGLE_SIGN_IN_FAILED", "Google sign-in could not be verified. Please try again.", 401
        ) from None


async def verify_google_token(credential):
    audience = settings().google_client_id
    if not audience:
        raise DomainError("GOOGLE_NOT_CONFIGURED", "Google sign-in is not enabled yet.", 503)
    try:
        await asyncio.wait_for(verify_slots.acquire(), timeout=1)
    except TimeoutError:
        raise DomainError("GOOGLE_BUSY", "Google sign-in is busy. Please try again.", 503) from None
    task = asyncio.create_task(asyncio.to_thread(_verify, credential, audience))

    def finished(result):
        verify_slots.release()
        if not result.cancelled():
            result.exception()

    task.add_done_callback(finished)
    return await asyncio.shield(task)
