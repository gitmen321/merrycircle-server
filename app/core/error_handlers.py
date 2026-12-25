from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.core.config import settings
from app.core.errors import DomainError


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


async def domain_error(request, exc):
    response = error_response(request, exc.code, exc.message, exc.status, exc.details)
    retry = exc.details.get("retry_after_seconds")
    if exc.status in {429, 503} and isinstance(retry, int) and retry > 0:
        response.headers["Retry-After"] = str(retry)
    return response


async def validation_error(request, exc):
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
            fields.append({"field": ".".join((str(x) for x in error["loc"])), "message": error["msg"]})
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


async def integrity_error(request, exc):
    return error_response(
        request, "DATA_CONFLICT", "This action conflicts with the current state. Refresh and try again.", 409
    )


async def database_error(request, exc):
    return error_response(
        request, "DATABASE_UNAVAILABLE", "The service is temporarily unavailable. Please retry shortly.", 503
    )


def install_error_handlers(app):
    for kind, handler in [
        (DomainError, domain_error),
        (RequestValidationError, validation_error),
        (IntegrityError, integrity_error),
        (DBAPIError, database_error),
        (PoolTimeout, database_error),
    ]:
        app.add_exception_handler(kind, handler)
