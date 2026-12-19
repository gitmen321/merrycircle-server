"""Stable standalone worker entrypoint: python -m app.worker."""

import asyncio
import sys

from app.jobs.worker import run

if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run())
