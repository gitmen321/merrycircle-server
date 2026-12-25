"""Scoped keyset pagination, with a temporary legacy offset adapter."""

import base64
import binascii
import hashlib
import hmac
import json
import time
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, select, tuple_

from app.core.config import settings
from app.core.errors import DomainError, require


def _binding(scope, filters, actor):
    value = json.dumps([scope, filters, str(actor)], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(value.encode()).hexdigest()


def _secret():
    require(
        len(settings().secret_key) >= 32,
        "CONFIGURATION_REQUIRED",
        "Pagination is temporarily unavailable.",
        503,
    )
    return settings().secret_key.encode()


def encode_cursor(value, record_id, binding):
    if isinstance(value, datetime):
        kind, value = "datetime", value.isoformat()
    else:
        kind = "value"
    body = json.dumps(
        {"v": 1, "b": binding, "x": int(time.time()) + 3600, "k": kind, "s": value, "id": str(record_id)},
        separators=(",", ":"),
    ).encode()
    signature = hmac.digest(_secret(), body, "sha256")
    return base64.urlsafe_b64encode(signature + body).decode().rstrip("=")


def decode_cursor(token, binding):
    key = _secret()
    try:
        if len(token) > 1600:
            raise ValueError
        raw = base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True)
        signature, body = raw[:32], raw[32:]
        if not hmac.compare_digest(signature, hmac.digest(key, body, "sha256")):
            raise ValueError
        value = json.loads(body)
        if value["v"] != 1 or value["b"] != binding or value["x"] <= time.time():
            raise ValueError
        anchor = datetime.fromisoformat(value["s"]) if value["k"] == "datetime" else value["s"]
        return anchor, UUID(value["id"])
    except (ValueError, TypeError, KeyError, binascii.Error):
        raise DomainError(
            "INVALID_CURSOR", "This page link expired or changed. Return to the first page.", 422
        ) from None


async def paginate(
    db,
    stmt,
    model,
    column,
    *,
    scope,
    filters,
    actor=None,
    descending=True,
    page=1,
    page_size=20,
    pagination="offset",
    cursor=None,
    include_total=False,
    row_value=None,
    row_id=None,
    tuples=False,
    allow_null=None,
):
    require(
        pagination in {"offset", "cursor"}, "INVALID_PAGINATION", "Choose a supported pagination mode.", 422
    )
    require(
        not cursor or pagination == "cursor",
        "INVALID_CURSOR",
        "Choose cursor pagination for this page link.",
        422,
    )
    require(
        1 <= page_size <= 100 and 1 <= page <= 1000,
        "INVALID_PAGINATION",
        "Use a supported page size or cursor navigation.",
        422,
    )
    ordering = column.desc() if descending else column.asc()
    if pagination == "offset":
        total = await db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
        result = await db.execute(
            stmt.order_by(ordering, model.id).offset((page - 1) * page_size).limit(page_size)
        )
        rows = result.all() if tuples else result.scalars().all()
        return rows, {"total": total, "page": page, "page_size": page_size}
    require(page == 1, "INVALID_PAGINATION", "Use the cursor to continue browsing.", 422)
    binding = _binding(scope, [filters, descending, page_size], actor)
    nullable = column.nullable if allow_null is None else allow_null
    total = (
        await db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
        if include_total
        else None
    )
    if cursor:
        value, record_id = decode_cursor(cursor, binding)
        if value is None:
            stmt = stmt.where(column.is_(None), model.id < record_id if descending else model.id > record_id)
        else:
            pair = tuple_(column, model.id)
            comparison = pair < (value, record_id) if descending else pair > (value, record_id)
            stmt = stmt.where(or_(comparison, column.is_(None)) if nullable else comparison)
    if nullable:
        ordering = ordering.nulls_last()
    result = await db.execute(
        stmt.order_by(ordering, model.id.desc() if descending else model.id).limit(page_size + 1)
    )
    all_rows = result.all() if tuples else result.scalars().all()
    more, rows = len(all_rows) > page_size, all_rows[:page_size]
    next_cursor = None
    if more:
        last = rows[-1]
        next_cursor = encode_cursor(
            row_value(last) if row_value else getattr(last, column.key),
            row_id(last) if row_id else last.id,
            binding,
        )
    return rows, {"total": total, "page_size": page_size, "has_more": more, "next_cursor": next_cursor}
