import json
import logging
import time
import traceback
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import Request

from app.core.config import settings
from app.core.error_handlers import error_response
from app.core.observability import request_id
from app.middleware.cache import apply_cache_policy

logger = logging.getLogger("merrycircle")


async def request_logging(request: Request, call_next):
    request.state.request_id = str(uuid4())
    request_token = request_id.set(request.state.request_id)
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        # Trace locations only: exception messages may contain SQL parameters or credentials.
        logger.error(
            json.dumps(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "severity": "ERROR",
                    "request_id": request.state.request_id,
                    "code": type(exc).__name__,
                    "trace": traceback.format_tb(exc.__traceback__),
                    "release": settings().release,
                }
            )
        )
        response = error_response(
            request, "INTERNAL_ERROR", "Something went wrong. Share the support ID if it continues.", 500
        )
    route = request.scope.get("route")
    logger.info(
        json.dumps(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "severity": "INFO",
                "request_id": request.state.request_id,
                "method": request.method,
                "route": getattr(route, "path", "unmatched"),
                "status": response.status_code,
                "code": getattr(request.state, "error_code", f"HTTP_{response.status_code}"),
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                "release": settings().release,
            }
        )
    )
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    apply_cache_policy(response)
    request_id.reset(request_token)
    return response
