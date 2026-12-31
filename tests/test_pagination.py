from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.core.config import settings
from app.core.errors import DomainError
from app.database.models import Event, Notification
from app.database.pagination import _binding, decode_cursor, encode_cursor, paginate


@pytest.fixture(autouse=True)
def cursor_secret(monkeypatch):
    monkeypatch.setattr(settings(), "secret_key", "synthetic-cursor-test-secret-32-characters")


@pytest.mark.parametrize("value", [datetime(2026, 12, 25, tzinfo=UTC), 1234, "Same name", None])
def test_cursor_roundtrip_and_scope(value):
    binding, record_id = _binding("events", ["coffee"], "account-a"), uuid4()
    token = encode_cursor(value, record_id, binding)
    assert decode_cursor(token, binding) == (value, record_id)
    for other in [
        _binding("events", ["christmas"], "account-a"),
        _binding("events", ["coffee"], "account-b"),
    ]:
        with pytest.raises(DomainError, match="INVALID_CURSOR"):
            decode_cursor(token, other)


def test_expired_and_modified_cursors_are_rejected(monkeypatch):
    import app.database.pagination as module

    token = encode_cursor("value", uuid4(), "scope")
    for invalid in ["invalid", "!", "x" * 1601, ("B" if token[0] == "A" else "A") + token[1:]]:
        with pytest.raises(DomainError):
            decode_cursor(invalid, "scope")
    monkeypatch.setattr(module.time, "time", lambda: 9999999999)
    with pytest.raises(DomainError):
        decode_cursor(token, "scope")


async def test_cursor_queries_have_seek_limit_and_no_offset_or_count():
    now = datetime(2026, 12, 25, tzinfo=UTC)
    rows = [SimpleNamespace(id=uuid4(), created_at=now) for _ in range(3)]
    result = Mock()
    result.scalars.return_value.all.return_value = rows
    db = SimpleNamespace(execute=AsyncMock(return_value=result), scalar=AsyncMock())
    kwargs = dict(scope="notifications", filters=[], actor="a", page_size=2, pagination="cursor")
    selected, metadata = await paginate(
        db, select(Notification), Notification, Notification.created_at, **kwargs
    )
    assert selected == rows[:2]
    assert metadata["has_more"] is True
    await paginate(
        db,
        select(Notification),
        Notification,
        Notification.created_at,
        cursor=metadata["next_cursor"],
        **kwargs,
    )
    sql = str(db.execute.await_args.args[0].compile(dialect=postgresql.dialect()))
    assert "OFFSET" not in sql and "count(" not in sql
    assert "(merrycircle.notifications.created_at, merrycircle.notifications.id) <" in sql
    assert "created_at DESC, merrycircle.notifications.id DESC" in sql
    db.scalar.assert_not_awaited()


async def test_nullable_sort_continues_within_null_tail():
    result = Mock()
    result.scalars.return_value.all.return_value = []
    db = SimpleNamespace(execute=AsyncMock(return_value=result), scalar=AsyncMock())
    binding = _binding("drafts", [[], True, 20], "a")
    await paginate(
        db,
        select(Event),
        Event,
        Event.starts_at,
        scope="drafts",
        filters=[],
        actor="a",
        pagination="cursor",
        cursor=encode_cursor(None, uuid4(), binding),
    )
    sql = str(db.execute.await_args.args[0].compile(dialect=postgresql.dialect()))
    assert "starts_at IS NULL" in sql and "NULLS LAST" in sql
    assert "OFFSET" not in sql
