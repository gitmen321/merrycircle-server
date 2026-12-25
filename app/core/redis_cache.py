"""Bounded public-list cache. Redis failure never blocks database reads."""

import asyncio
import json
import logging
import time
from hashlib import sha256

from redis.asyncio import BlockingConnectionPool, Redis

from app.core.config import settings
from app.core.debug import debug_print

# All entries share a bounded LRU index. Only cache keys may be evicted.
PUT = """
if (redis.call('GET', KEYS[3]) or '0') ~= ARGV[4] then return 0 end
redis.call('SET', KEYS[2], ARGV[1], 'EX', ARGV[2])
local now = redis.call('TIME')
redis.call('ZADD', KEYS[1], now[1] + now[2]/1000000, KEYS[2])
local excess = redis.call('ZCARD', KEYS[1]) - tonumber(ARGV[3])
if excess > 0 then
  local old = redis.call('ZRANGE', KEYS[1], 0, excess-1)
  for _,key in ipairs(old) do redis.call('DEL', key) end
  redis.call('ZREMRANGEBYRANK', KEYS[1], 0, excess-1)
end
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2])+60)
return 1
"""
GET = """
local epoch = redis.call('GET', KEYS[3]) or '0'
local value = redis.call('GET', KEYS[2])
if value then
 local now = redis.call('TIME')
 redis.call('ZADD', KEYS[1], now[1] + now[2]/1000000, KEYS[2])
else redis.call('ZREM', KEYS[1], KEYS[2]) end
return {epoch, value or ''}
"""
INVALIDATE = """
redis.call('INCR',KEYS[2])
redis.call('EXPIRE',KEYS[2],3600)
local keys = redis.call('ZRANGE', KEYS[1], 0, -1)
for _,key in ipairs(keys) do redis.call('DEL',key) end
redis.call('DEL',KEYS[1])
return #keys
"""


class PublicCache:
    def __init__(self):
        self.client = None
        self.unavailable_until = 0.0
        self.generation = 0
        self.missing_configuration_reported = False

    def prefix(self):
        return f"merrycircle:{settings().environment}:{{public-cache-v1}}:"

    async def execute(self, script, *args):
        config = settings()
        if not config.redis_url.get_secret_value():
            if not self.missing_configuration_reported:
                logging.getLogger("merrycircle").warning('{"code":"REDIS_NOT_CONFIGURED"}')
                self.missing_configuration_reported = True
            debug_print("redis", "BYPASS: REDIS_URL is not configured")
            return None
        if time.monotonic() < self.unavailable_until:
            debug_print("redis", "BYPASS: circuit open; using PostgreSQL")
            return None
        try:
            if self.client is None:
                pool = BlockingConnectionPool.from_url(
                    config.redis_url.get_secret_value(),
                    socket_connect_timeout=0.3,
                    socket_timeout=0.3,
                    max_connections=4,
                    timeout=0.3,
                    retry_on_timeout=False,
                )
                self.client = Redis(connection_pool=pool)
            async with asyncio.timeout(0.5):
                return await self.client.eval(script, *args)
        except Exception:
            debug_print("redis", "UNAVAILABLE: circuit opened; using PostgreSQL")
            # Do not log provider exceptions: they can contain connection credentials.
            self.unavailable_until = time.monotonic() + config.cache_ttl_seconds + 1
            logging.getLogger("merrycircle").warning('{"code":"REDIS_CACHE_BYPASS"}')
            return None

    def key(self, value):
        return self.prefix() + sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()

    async def get(self, key):
        if not settings().cache_enabled:
            debug_print("cache", "DISABLED: using PostgreSQL")
            return None, None
        response = await self.execute(GET, 3, self.prefix() + "lru", key, self.prefix() + "epoch")
        if response is None:
            debug_print("cache", "BYPASS: using PostgreSQL")
            return None, None
        epoch, raw = response
        debug_print(
            "cache", "HIT: rechecking current data in PostgreSQL" if raw else "MISS: loading from PostgreSQL"
        )
        try:
            logging.getLogger("merrycircle").info('{"code":"CACHE_HIT"}' if raw else '{"code":"CACHE_MISS"}')
            return (json.loads(raw) if raw else None), epoch.decode()
        except (ValueError, TypeError):
            return None, epoch.decode()

    async def put(self, key, value, generation, epoch):
        # A mutation in this process must not repopulate a just-invalidated entry.
        if generation != self.generation or epoch is None or not settings().cache_enabled:
            debug_print("cache", "WRITE SKIPPED: disabled, unavailable or invalidated during load")
            return
        body = json.dumps(value, default=str)
        if len(body.encode()) <= 65536:
            result = await self.execute(
                PUT,
                3,
                self.prefix() + "lru",
                key,
                self.prefix() + "epoch",
                body,
                settings().cache_ttl_seconds,
                settings().cache_max_entries,
                epoch,
            )
            debug_print(
                "cache",
                f"STORED: TTL={settings().cache_ttl_seconds}s"
                if result == 1
                else "WRITE SKIPPED: unavailable or stale epoch",
            )
        else:
            debug_print("cache", "WRITE SKIPPED: payload exceeds size limit")

    async def invalidate(self):
        self.generation += 1
        removed = await self.execute(INVALIDATE, 2, self.prefix() + "lru", self.prefix() + "epoch")
        debug_print(
            "cache",
            f"INVALIDATED after commit: removed {removed} entries"
            if removed is not None
            else "INVALIDATION unavailable: TTL and live database checks remain active",
        )

    async def close(self):
        if self.client:
            await self.client.aclose(close_connection_pool=True)
            self.client = None


public_cache = PublicCache()
