"""Windows-safe async entrypoint. Run from server/ with .venv's Python."""

import asyncio
import sys

import uvicorn

if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    server = uvicorn.Server(
        uvicorn.Config("app.main:app", host="127.0.0.1", port=8000, access_log=False, proxy_headers=False)
    )
    asyncio.run(
        server.serve(),
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else asyncio.new_event_loop,
    )
