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
