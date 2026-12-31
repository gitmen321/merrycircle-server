from fastapi import APIRouter

from app.controllers.health import HealthController
from app.services.health import required_schema_revision as required_schema_revision

router = APIRouter()


@router.get("/health/live", tags=["Health"])
async def live():
    return await HealthController.live()


@router.get("/health/ready", tags=["Health"])
async def ready():
    return await HealthController.ready()
