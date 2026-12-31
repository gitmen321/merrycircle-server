"""One service instance uses the request's existing transaction and identity."""

from app.domain.context import Context
from app.repositories.base import BaseRepository


class BaseService:
    repository_type = BaseRepository
    repository: BaseRepository

    def __init__(self, repository: BaseRepository, ctx: Context):
        self.repository = self.repository_type.coerce(repository)
        self.ctx = ctx
