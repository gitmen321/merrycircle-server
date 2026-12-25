import asyncio
import json
from contextlib import asynccontextmanager, suppress

from app.core.config import settings


@asynccontextmanager
async def lifespan(app):
    from app.core.observability import configure

    config = settings()
    configure().info(
        json.dumps(
            {
                "code": "BACKEND_STARTUP",
                "environment": config.environment,
                "log_destination": "stdout"
                if config.environment == "production" or config.log_to_stdout
                else "file",
                "redis_configured": bool(config.redis_url.get_secret_value()),
                "cache_enabled": config.cache_enabled,
            }
        )
    )
    task = None
    if settings().run_worker_in_api:
        from app.jobs.worker import run

        task = asyncio.create_task(run(), name="merrycircle-inbox-worker")
    try:
        yield
    finally:
        from app.core.redis_cache import public_cache

        await public_cache.close()
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
