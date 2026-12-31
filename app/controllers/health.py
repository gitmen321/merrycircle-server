"""Translate health checks into their public HTTP response."""

from fastapi.responses import JSONResponse

from app.repositories.health import HealthRepository
from app.services.health import HealthService


class HealthController:
    @staticmethod
    async def live():
        return {"status": "ok", "service": "MerryCircle"}

    @staticmethod
    async def ready():
        if not await HealthService(HealthRepository()).is_ready():
            return JSONResponse(status_code=503, content={"status": "not_ready"})
        return {"status": "ready"}
