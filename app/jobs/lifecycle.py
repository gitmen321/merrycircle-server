import asyncio
from contextlib import asynccontextmanager, suppress

from app.core.config import settings


@asynccontextmanager
async def lifespan(app):
    task = None
    if settings().run_worker_in_api:
        from app.jobs.worker import run

        task = asyncio.create_task(run(), name="merrycircle-inbox-worker")
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
