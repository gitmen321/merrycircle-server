from fastapi import APIRouter

from app.auth.dependencies import USER as CTX
from app.controllers.users import UsersController
from app.database.connection import DB
from app.schemas.api import (
    ProfileUpdate,
    UserView,
)

router = APIRouter(prefix="/api/v1")


@router.get("/me", response_model=UserView, tags=["Identity and organizations"])
async def me(db: DB, ctx: CTX):
    return await UsersController(db, ctx).me()


@router.patch("/me", response_model=UserView, tags=["Identity and organizations"])
async def edit_me(data: ProfileUpdate, db: DB, ctx: CTX):
    return await UsersController(db, ctx).edit_me(data=data)
