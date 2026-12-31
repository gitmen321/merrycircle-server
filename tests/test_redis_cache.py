import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.core.redis_cache import PublicCache


async def test_outage_bypasses_cache_and_opens_circuit(monkeypatch):
    monkeypatch.setattr(settings(), "redis_url", SecretStr("rediss://unused.invalid:6379"))
    cache = PublicCache()
    cache.client = type("Broken", (), {"eval": AsyncMock(side_effect=ConnectionError)})()
    assert await cache.get(cache.key("one")) == (None, None)
    assert await cache.get(cache.key("two")) == (None, None)
    assert cache.client.eval.await_count == 1


async def test_disabled_cache_never_connects(monkeypatch):
    monkeypatch.setattr(settings(), "cache_enabled", False)
    cache = PublicCache()
    assert await cache.get("unused") == (None, None)
    assert cache.client is None


async def test_invalid_cursor_page_cannot_bypass_validation_with_cache(monkeypatch):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from app.core.errors import DomainError
    from app.core.redis_cache import public_cache
    from app.repositories import events as event_queries
    from app.services import events

    get = AsyncMock()
    monkeypatch.setattr(public_cache, "get", get)
    monkeypatch.setattr(event_queries, "clock", AsyncMock(return_value=datetime.now(UTC)))
    monkeypatch.setattr(
        event_queries,
        "paginate",
        AsyncMock(side_effect=DomainError("INVALID_PAGINATION", "Invalid page", 422)),
    )
    with pytest.raises(DomainError):
        await events.EventsService(None, SimpleNamespace(user=None)).discovery(
            city="",
            category="",
            theme="",
            price="",
            gift=False,
            date_from="",
            date_to="",
            page=2,
            page_size=20,
            sort="date",
            pagination="cursor",
        )
    get.assert_not_awaited()


@pytest.mark.parametrize("rollback", [False, True])
async def test_invalidation_occurs_only_after_successful_commit(monkeypatch, rollback):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from app.core.redis_cache import public_cache
    from app.database import connection

    events = []

    @asynccontextmanager
    async def transaction():
        try:
            yield
        except RuntimeError:
            events.append("rollback")
            raise
        else:
            events.append("commit")

    db = SimpleNamespace(info={"invalidate_public_cache": True}, begin=transaction)

    @asynccontextmanager
    async def session():
        yield db

    async def invalidate():
        events.append("invalidate")

    monkeypatch.setattr(connection, "session_factory", lambda: session)
    monkeypatch.setattr(public_cache, "invalidate", invalidate)
    iterator = connection.database()
    await anext(iterator)
    if rollback:
        with pytest.raises(RuntimeError):
            await iterator.athrow(RuntimeError("synthetic rollback"))
        assert events == ["rollback"]
    else:
        with pytest.raises(StopAsyncIteration):
            await anext(iterator)
        assert events == ["commit", "invalidate"]


@pytest.mark.integration
async def test_live_redis_expiry_lru_invalidation_and_token_bucket(monkeypatch):
    import os

    if os.environ.get("TEST_REDIS_CONFIRM") != "true":
        pytest.skip("Explicit opt-in required for isolated Redis test keys")
    if not settings().redis_url.get_secret_value():
        pytest.skip("Redis is not configured")
    from app.core.rate_limit import TOKEN_BUCKET

    monkeypatch.setattr(settings(), "cache_enabled", True)
    monkeypatch.setattr(settings(), "cache_ttl_seconds", 5)
    monkeypatch.setattr(settings(), "cache_max_entries", 2)
    cache = PublicCache()
    prefix = f"merrycircle:test:{{redis-test-{uuid4().hex}}}:"
    monkeypatch.setattr(cache, "prefix", lambda: prefix)
    keys = [cache.key(i) for i in range(3)]
    try:
        value, epoch = await cache.get(keys[0])
        assert value is None and epoch is not None, "Redis connection unavailable"
        await cache.put(keys[0], {"ids": ["synthetic"]}, cache.generation, epoch)
        assert (await cache.get(keys[0]))[0] == {"ids": ["synthetic"]}
        await cache.put(keys[1], {"ids": ["second"]}, cache.generation, epoch)
        await cache.get(keys[0])
        await cache.put(keys[2], {"ids": ["third"]}, cache.generation, epoch)
        assert (await cache.get(keys[1]))[0] is None
        await cache.invalidate()
        # A reader that began before invalidation cannot refill the old snapshot.
        await cache.put(keys[0], {"ids": ["late"]}, cache.generation, epoch)
        assert (await cache.get(keys[0]))[0] is None
        _, epoch = await cache.get(keys[0])
        await cache.put(keys[0], {"ids": ["expires"]}, cache.generation, epoch)
        await asyncio.sleep(5.1)
        assert (await cache.get(keys[0]))[0] is None
        results = await asyncio.gather(
            *(cache.execute(TOKEN_BUCKET, 1, prefix + "bucket", 3, 60) for _ in range(8))
        )
        assert results.count(0) == 3
        assert all(value is not None for value in results)
    finally:
        if cache.client:
            await cache.client.delete(*keys, prefix + "lru", prefix + "epoch", prefix + "bucket")
        await cache.close()
