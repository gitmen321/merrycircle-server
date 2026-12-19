"""One service instance uses the request's existing transaction and identity."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import Context


class BaseService:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.db = db
        self.ctx = ctx
