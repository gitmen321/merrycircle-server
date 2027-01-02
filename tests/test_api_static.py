import httpx

from app.main import app


async def test_liveness_does_not_depend_on_database():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health/live")
        assert response.status_code == 200
        assert response.headers["X-Request-ID"]


async def test_database_pool_backpressure_returns_safe_503(monkeypatch):
    from fastapi import FastAPI
    from sqlalchemy.exc import TimeoutError as PoolTimeout

    from app.core.config import settings
    from app.core.error_handlers import install_error_handlers

    monkeypatch.setattr(settings(), "environment", "production")
    sample = FastAPI()
    install_error_handlers(sample)

    @sample.get("/pool-exhausted")
    async def exhausted():
        raise PoolTimeout("private-connection-details")

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=sample), base_url="http://test") as client:
        response = await client.get("/pool-exhausted")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert response.json()["error"]["debug"] is False
    assert "private-connection-details" not in response.text
    assert response.headers["Cache-Control"] == "no-store"


def test_openapi_has_business_operations_and_no_card_fields():
    schema = app.openapi()
    assert "/api/v1/events/{event_id}/bookings" in schema["paths"]
    assert "/api/v1/events/{event_id}/my-recipient" in schema["paths"]
    assert "card_number" not in str(schema)


def test_structured_logger_drops_unapproved_sensitive_keys():
    import json
    import logging

    from app.core.observability import SafeJSON

    record = logging.LogRecord(
        "merrycircle",
        logging.ERROR,
        "",
        1,
        json.dumps(
            {"code": "TEST", "password": "secret", "recipient": "private", "request_id": "support-id"}
        ),
        (),
        None,
    )
    output = SafeJSON().format(record)
    assert "secret" not in output and "private" not in output
    assert json.loads(output)["request_id"] == "support-id"


async def test_production_validation_hides_debug_paths_and_submitted_values(monkeypatch):
    import json

    from fastapi import Request
    from fastapi.exceptions import RequestValidationError

    from app.core.config import settings
    from app.core.error_handlers import validation_error

    request = Request({"type": "http"})
    request.state.request_id = "debug-request-id"
    error = RequestValidationError(
        [
            {
                "loc": ("body", "venue", "map_link"),
                "type": "value_error",
                "msg": "Value error, Map link must use https",
                "input": "private-submitted-value",
            }
        ]
    )
    monkeypatch.setattr(settings(), "environment", "production")
    response = await validation_error(request, error)
    body = json.loads(response.body)["error"]
    assert response.status_code == 422
    assert body["debug"] is False
    assert "request_id" not in body
    assert body["details"]["fields"] == [
        {"field": "Map link", "message": "Enter a link starting with https://, or leave it empty."}
    ]
    assert "body.venue" not in response.body.decode()
    assert "private-submitted-value" not in response.body.decode()
    monkeypatch.setattr(settings(), "environment", "development")
    debug = json.loads((await validation_error(request, error)).body)["error"]
    assert debug["debug"] is True
    assert debug["request_id"] == "debug-request-id"
    assert debug["details"]["fields"][0]["field"] == "body.venue.map_link"


async def test_optional_hosted_worker_starts_and_stops_with_api(monkeypatch):
    import asyncio

    from app.core.config import settings
    from app.jobs import worker

    started, stopped = asyncio.Event(), asyncio.Event()

    async def fake_worker():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    monkeypatch.setattr(settings(), "run_worker_in_api", True)
    monkeypatch.setattr(worker, "run", fake_worker)
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(started.wait(), timeout=1)
        assert not stopped.is_set()
    assert stopped.is_set()


async def test_separate_worker_mode_does_not_start_an_api_worker(monkeypatch):
    from app.core.config import settings
    from app.jobs import worker

    async def forbidden():
        raise AssertionError("Standalone worker mode must not start another worker")

    monkeypatch.setattr(settings(), "run_worker_in_api", False)
    monkeypatch.setattr(worker, "run", forbidden)
    async with app.router.lifespan_context(app):
        pass


def test_hosted_logging_uses_redacted_stdout(monkeypatch, capsys):
    import logging

    from app.core.config import settings
    from app.core.observability import configure

    logger = logging.getLogger("merrycircle")
    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(settings(), "log_to_stdout", True)
    configure().info('{"code":"HOSTING_CHECK","password":"never-log-this"}')
    output = capsys.readouterr().out
    assert "HOSTING_CHECK" in output and "never-log-this" not in output


def test_production_forces_stdout_and_reenables_logger(monkeypatch, capsys):
    import logging

    from app.core.config import settings
    from app.core.observability import configure

    logger = logging.getLogger("merrycircle")
    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(logger, "disabled", True)
    monkeypatch.setattr(settings(), "environment", "production")
    monkeypatch.setattr(settings(), "log_to_stdout", False)
    configure().info('{"code":"PRODUCTION_LOGGING_CHECK","password":"must-stay-private"}')
    configure()
    assert len(logger.handlers) == 1
    assert not logger.disabled
    output = capsys.readouterr().out
    assert "PRODUCTION_LOGGING_CHECK" in output
    assert "must-stay-private" not in output


def test_logging_reconfigures_file_handler_to_stdout(monkeypatch, tmp_path, capsys):
    import logging

    from app.core.config import settings
    from app.core.observability import configure

    logger = logging.getLogger("merrycircle")
    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(settings(), "environment", "development")
    monkeypatch.setattr(settings(), "log_to_stdout", False)
    monkeypatch.setattr(settings(), "log_directory", str(tmp_path))
    configure()
    old = logger.handlers[0]
    monkeypatch.setattr(settings(), "environment", "production")
    configure().info('{"code":"LOGGER_RECONFIGURED"}')
    assert old not in logger.handlers and len(logger.handlers) == 1
    assert "LOGGER_RECONFIGURED" in capsys.readouterr().out
