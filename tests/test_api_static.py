import httpx

from app.main import app


async def test_liveness_does_not_depend_on_database():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health/live")
        assert response.status_code == 200
        assert response.headers["X-Request-ID"]


def test_openapi_has_business_operations_and_no_card_fields():
    schema = app.openapi()
    assert "/api/v1/events/{event_id}/bookings" in schema["paths"]
    assert "/api/v1/events/{event_id}/my-recipient" in schema["paths"]
    assert "card_number" not in str(schema)


def test_structured_logger_drops_unapproved_sensitive_keys():
    import json
    import logging

    from app.observability import SafeJSON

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

    from app.config import settings
    from app.main import validation_error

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
