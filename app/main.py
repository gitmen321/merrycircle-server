import asyncio
import json
import time
import traceback
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from .config import settings
from .db import session_factory
from .errors import DomainError
from .observability import configure, request_id
from .routes_admin import router as admin_router
from .routes_bookings import router as bookings_router
from .routes_events import router as events_router
from .routes_gifts import router as gifts_router
from .routes_identity import router as identity_router

logger = configure()


@asynccontextmanager
async def lifespan(app):
    task = None
    if settings().run_worker_in_api:
        from .worker import run

        task = asyncio.create_task(run(), name="merrycircle-inbox-worker")
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(
    title="MerryCircle API",
    version="0.1.0",
    description="Custom backend. Payments and host review are simulations.",
    lifespan=lifespan,
)
for router in [identity_router, events_router, bookings_router, gifts_router, admin_router]:
    app.include_router(router)


def error_response(request, code, message, status, details=None):
    request.state.error_code = code
    development = settings().environment == "development"
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
                "debug": development,
                **(
                    {"request_id": getattr(request.state, "request_id", "unavailable")} if development else {}
                ),
            }
        },
        headers={"Cache-Control": "no-store"},
    )


@app.exception_handler(DomainError)
async def domain_error(request, exc):
    return error_response(request, exc.code, exc.message, exc.status, exc.details)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Pydantic errors contain submitted input by default. Never serialize it.
    development = settings().environment == "development"
    labels = {
        "map_link": "Map link",
        "capacity": "Maximum guests",
        "ticket_price_paise": "Ticket price",
        "gift_opt_in_deadline": "Guests join by",
        "planned_draw_time": "Host can draw after",
    }
    fields = []
    for error in exc.errors():
        if development:
            fields.append({"field": ".".join(str(x) for x in error["loc"]), "message": error["msg"]})
            continue
        name = str(error["loc"][-1])
        label = labels.get(name, name.replace("_", " ").capitalize())
        message = {
            "missing": "This is required.",
            "string_too_short": "This is too short.",
            "string_too_long": "This is too long.",
            "literal_error": "Choose one of the available options.",
        }.get(error["type"], "Please check this value.")
        if name == "map_link":
            message = "Enter a link starting with https://, or leave it empty."
        fields.append({"field": label, "message": message})
    return error_response(
        request, "VALIDATION_FAILED", "Please check the following details.", 422, {"fields": fields}
    )


@app.exception_handler(IntegrityError)
async def integrity_error(request, exc):
    return error_response(
        request, "DATA_CONFLICT", "This action conflicts with the current state. Refresh and try again.", 409
    )


@app.exception_handler(DBAPIError)
@app.exception_handler(PoolTimeout)
async def database_error(request, exc):
    return error_response(
        request, "DATABASE_UNAVAILABLE", "The service is temporarily unavailable. Please retry shortly.", 503
    )


@app.middleware("http")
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
    response.headers["Cache-Control"] = "private, no-store"
    request_id.reset(request_token)
    return response


@app.get("/health/live", tags=["Health"])
async def live():
    return {"status": "ok", "service": "MerryCircle"}


@app.get("/health/ready", tags=["Health"])
async def ready():
    try:
        async with asyncio.timeout(5), session_factory()() as db:
            revision = await db.scalar(text("SELECT version_num FROM merrycircle.alembic_version"))
            if revision != "0001":
                raise RuntimeError("MIGRATION_REQUIRED")
    except Exception:
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    return {"status": "ready"}
