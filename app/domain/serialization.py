"""Stable JSON values for idempotency; independent of the HTTP framework."""

from dataclasses import asdict, is_dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import Enum
from pathlib import PurePath
from uuid import UUID

from pydantic import BaseModel


def json_value(value):
    # Preserve the existing encoder's alias and datetime representation. In
    # particular raw UTC datetimes use +00:00, while DTO JSON uses Pydantic's Z.
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True)
    if isinstance(value, Enum):
        return json_value(value.value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, (UUID, PurePath)):
        return str(value)
    if isinstance(value, Decimal):
        return int(value) if value.as_tuple().exponent >= 0 else float(value)
    if isinstance(value, bytes):
        return value.decode()
    if is_dataclass(value) and not isinstance(value, type):
        return json_value(asdict(value))
    if isinstance(value, dict):
        return {
            json_value(key): json_value(item) for key, item in value.items() if not str(key).startswith("_sa")
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        return [json_value(item) for item in value]
    raise TypeError(f"Unsupported idempotency value type: {type(value).__name__}")
