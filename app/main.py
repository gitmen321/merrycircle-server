"""Application composition only. See routes/, controllers/, services/, repositories/, and database/."""

from fastapi import FastAPI

from app.core.error_handlers import install_error_handlers
from app.core.observability import configure
from app.jobs.lifecycle import lifespan
from app.middleware.request_limits import RequestLimits
from app.middleware.request_logging import request_logging
from app.routes.router import router

configure()
app = FastAPI(
    title="MerryCircle API",
    version="0.1.0",
    description="Custom backend. Payments and host review are simulations.",
    lifespan=lifespan,
)
app.include_router(router)
install_error_handlers(app)
app.add_middleware(RequestLimits)
app.middleware("http")(request_logging)
