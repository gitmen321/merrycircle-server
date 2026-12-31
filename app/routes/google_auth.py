from fastapi import APIRouter, Request, Response

from app.auth.dependencies import CTX, USER
from app.controllers.google_auth import GoogleAuthController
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

router = APIRouter(prefix="/api/v1/auth/google", tags=["User Google sign-in"])


@router.get("/config", response_model=GoogleConfig)
async def config(ctx: CTX):
    return await GoogleAuthController.config()


@router.post("/challenge", response_model=GoogleChallenge)
async def challenge(data: GoogleChallengeInput, request: Request, db: DB, ctx: CTX):
    return await GoogleAuthController(db, ctx).challenge(data=data, request=request)


@router.post("/login", response_model=SessionView)
async def login(data: GoogleLogin, request: Request, response: Response, db: DB, ctx: CTX):
    return await GoogleAuthController(db, ctx).login(data=data, request=request, response=response)


@router.get("/status", response_model=GoogleStatus)
async def status(db: DB, ctx: USER):
    return await GoogleAuthController(db, ctx).status()


@router.post("/link", response_model=SessionView)
async def link(data: GoogleLink, request: Request, response: Response, db: DB, ctx: USER):
    return await GoogleAuthController(db, ctx).link(data=data, request=request, response=response)
