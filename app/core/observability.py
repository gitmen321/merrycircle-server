import json
import logging
import time
from contextvars import ContextVar
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from sqlalchemy import event

from app.core.config import settings

request_id = ContextVar("request_id", default=None)


class SafeJSON(logging.Formatter):
    allowed = {
        "timestamp",
        "severity",
        "request_id",
        "release",
        "code",
        "route",
        "method",
        "status",
        "duration_ms",
        "trace",
        "error_type",
        "job_id",
        "attempt",
        "operation",
        "environment",
        "log_destination",
        "redis_configured",
        "cache_enabled",
        "backend",
        "actor_id",
    }

    def format(self, record):
        try:
            fields = json.loads(record.getMessage())
            if not isinstance(fields, dict):
                fields = {"code": "UNSTRUCTURED_EVENT"}
        except (ValueError, TypeError):
            fields = {"code": "UNSTRUCTURED_EVENT"}
        fields = {k: v for k, v in fields.items() if k in self.allowed}
        fields.update(
            timestamp=datetime.now(UTC).isoformat(), severity=record.levelname, release=settings().release
        )
        fields.setdefault("request_id", request_id.get())
        return json.dumps(fields)


def configure(filename="server.log"):
    logger = logging.getLogger("merrycircle")
    logger.setLevel(logging.INFO)
    logger.disabled = False
    logger.propagate = False
    stdout = settings().environment == "production" or settings().log_to_stdout
    target = "stdout" if stdout else "file"
    for existing in list(logger.handlers):
        if getattr(existing, "merrycircle_target", target) != target:
            logger.removeHandler(existing)
            existing.close()
    if not any(getattr(handler, "merrycircle_target", None) == target for handler in logger.handlers):
        if stdout:
            import sys

            handler = logging.StreamHandler(sys.stdout)
        else:
            directory = Path(settings().log_directory)
            directory.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(
                directory / filename, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
            )
        handler.setFormatter(SafeJSON())
        handler.merrycircle_target = target
        logger.addHandler(handler)
    return logger


def track_slow_queries(engine):
    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def start(connection, cursor, statement, parameters, context, executemany):
        context._mc_started = time.perf_counter()

    @event.listens_for(engine.sync_engine, "after_cursor_execute")
    def finish(connection, cursor, statement, parameters, context, executemany):
        duration = (time.perf_counter() - context._mc_started) * 1000
        if duration >= 500:
            logging.getLogger("merrycircle").info(
                json.dumps(
                    {
                        "code": "SLOW_DATABASE_QUERY",
                        "operation": statement.lstrip().split(None, 1)[0][:12].upper(),
                        "duration_ms": round(duration, 2),
                    }
                )
            )
