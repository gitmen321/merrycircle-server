"""HTTP input/output adapter; business decisions stay in services."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.context import Context
from app.repositories.admin import AdminRepository
from app.schemas.api import Decision, Reason
from app.services.admin import AdminService


class AdminController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.admin_service = AdminService(AdminRepository(db), ctx)

    async def admin_statistics(
        self, seed: str = "all", date_from: datetime | None = None, date_to: datetime | None = None
    ):
        return await self.admin_service.admin_statistics(seed=seed, date_from=date_from, date_to=date_to)

    async def directory_list(
        self,
        directory: str,
        search: str = "",
        status: str = "",
        city: str = "",
        sort: str = "newest",
        page: int = 1,
        page_size: int = 20,
        pagination: str = "offset",
        cursor: str | None = None,
        include_total: bool = False,
    ):
        return await self.admin_service.directory_list(
            directory=directory,
            search=search,
            status=status,
            city=city,
            sort=sort,
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )

    async def directory_detail(self, directory: str, record_id: UUID):
        return await self.admin_service.directory_detail(directory=directory, record_id=record_id)

    async def review_decision(self, review_id: UUID, data: Decision, idempotency_key: str | None = None):
        return await self.admin_service.review_decision(
            review_id=review_id, data=data, idempotency_key=idempotency_key
        )

    async def moderate(
        self,
        directory: str,
        record_id: UUID,
        action_name: str,
        data: Reason,
        idempotency_key: str | None = None,
    ):
        return await self.admin_service.moderate(
            directory=directory,
            record_id=record_id,
            action_name=action_name,
            data=data,
            idempotency_key=idempotency_key,
        )
