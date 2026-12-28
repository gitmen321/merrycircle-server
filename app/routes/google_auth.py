from fastapi import APIRouter, Request, Response

from app.auth.dependencies import CTX, USER
from app.core.config import settings
from app.database.connection import DB
from app.schemas.api import SessionView
from app.schemas.google_auth import (
    GoogleChallenge,
    GoogleChallengeInput,
    GoogleConfig,
    GoogleLink,
    GoogleLogin,
    GoogleStatus,
)
from app.services.google_auth import GoogleAuthService

router = APIRouter(prefix="/api/v1/auth/google", tags=["User Google sign-in"])


@router.get("/config", response_model=GoogleConfig)
async def config(ctx: CTX):
    value = settings().google_client_id
    return GoogleConfig(enabled=bool(value), client_id=value or None)


@router.post("/challenge", response_model=GoogleChallenge)
async def challenge(data: GoogleChallengeInput, request: Request, db: DB, ctx: CTX):
    return await GoogleAuthService(db, ctx).challenge(data, request)


@router.post("/login", response_model=SessionView)
async def login(data: GoogleLogin, request: Request, response: Response, db: DB, ctx: CTX):
    return await GoogleAuthService(db, ctx).login(data, request, response)


@router.get("/status", response_model=GoogleStatus)
async def status(db: DB, ctx: USER):
    return await GoogleAuthService(db, ctx).status()


@router.post("/link", response_model=SessionView)
async def link(data: GoogleLink, request: Request, response: Response, db: DB, ctx: USER):
    return await GoogleAuthService(db, ctx).link(data, request, response)
