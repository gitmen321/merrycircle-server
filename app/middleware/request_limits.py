"""Bound request buffering before FastAPI parses JSON or executes mutations."""

import asyncio

from starlette.requests import Request

from app.core.config import settings
from app.core.error_handlers import error_response


class RequestLimits:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)

        async def reject(code, message, status):
            await error_response(request, code, message, status)(scope, receive, send)

        if len(scope.get("query_string", b"")) > 4096:
            return await reject("QUERY_TOO_LARGE", "Shorten your search or filters.", 414)
        maximum = settings().max_request_bytes
        lengths = request.headers.getlist("content-length")
        if lengths:
            try:
                if len(lengths) != 1 or int(lengths[0]) < 0:
                    raise ValueError
                if int(lengths[0]) > maximum:
                    return await reject("REQUEST_TOO_LARGE", "This request is too large.", 413)
            except ValueError:
                return await reject("INVALID_REQUEST", "Check the request and try again.", 400)
        body = bytearray()
        try:
            async with asyncio.timeout(10):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    if len(body) + len(chunk) > maximum:
                        return await reject("REQUEST_TOO_LARGE", "This request is too large.", 413)
                    body.extend(chunk)
                    if not message.get("more_body", False):
                        break
        except TimeoutError:
            return await reject("REQUEST_TIMEOUT", "The request took too long. Please try again.", 408)
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
