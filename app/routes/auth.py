from fastapi import APIRouter, Request, Response

from app.auth.dependencies import CTX
from app.database.connection import DB
from app.schemas.api import (
    Login,
    Recovery,
    Registration,
    Result,
    SessionView,
)
from app.services.auth import AuthService

router = APIRouter(prefix="/api/v1")


@router.get("/auth/session", response_model=SessionView, tags=["Identity and organizations"])
async def current_session(response: Response, db: DB, ctx: CTX):
    return await AuthService(db, ctx).current_session(response=response)


@router.post(
    "/auth/register", response_model=SessionView, status_code=201, tags=["Identity and organizations"]
)
async def register(data: Registration, request: Request, response: Response, db: DB, ctx: CTX):
    return await AuthService(db, ctx).register(data=data, request=request, response=response)


@router.post("/auth/login", response_model=SessionView, tags=["Identity and organizations"])
@router.post("/admin/auth/login", response_model=SessionView, tags=["Identity and organizations"])
async def login(data: Login, request: Request, response: Response, db: DB, ctx: CTX):
    return await AuthService(db, ctx).login(data=data, request=request, response=response)


@router.post("/auth/logout", status_code=204, tags=["Identity and organizations"])
async def logout(response: Response, db: DB, ctx: CTX):
    return await AuthService(db, ctx).logout(response=response)


@router.post("/auth/recovery/complete", response_model=Result, tags=["Identity and organizations"])
async def complete_recovery(data: Recovery, db: DB, ctx: CTX):
    return await AuthService(db, ctx).complete_recovery(data=data)
