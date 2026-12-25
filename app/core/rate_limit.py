import json
import logging
import time

from sqlalchemy import delete, select, tuple_
from sqlalchemy.dialects.postgresql import insert

from app.auth.passwords import digest
from app.core.config import settings
from app.core.debug import debug_print
from app.core.errors import DomainError
from app.core.redis_cache import public_cache
from app.database.connection import clock, rate_session_factory
from app.database.models import RateBucket

TOKEN_BUCKET = """
local now = redis.call('TIME')
local seconds = tonumber(now[1]) + tonumber(now[2])/1000000
local previous = redis.call('HMGET', KEYS[1], 'tokens', 'at')
local capacity = tonumber(ARGV[1])
local period = tonumber(ARGV[2])
local tokens = tonumber(previous[1]) or capacity
local at = tonumber(previous[2]) or seconds
tokens = math.min(capacity, tokens + math.max(0, seconds-at)*capacity/period)
local retry = 0
if tokens >= 1 then tokens = tokens-1 else retry = math.ceil((1-tokens)*period/capacity) end
redis.call('HSET',KEYS[1],'tokens',tokens,'at',seconds)
redis.call('EXPIRE',KEYS[1],math.ceil(period*2))
return retry
"""
next_cleanup = 0.0


async def rate_limit(scope: str, limit: int, seconds: int):
    global next_cleanup
    # Own transaction: failed login/validation must not roll back the attempt counter.
    async with rate_session_factory()() as db, db.begin():
        now = await clock(db)
        bucket = int(now.timestamp()) // seconds * seconds
        stmt = insert(RateBucket).values(key=digest(scope), bucket=bucket, count=1)
        stmt = stmt.on_conflict_do_update(
            index_elements=["key", "bucket"], set_={"count": RateBucket.count + 1}
        ).returning(RateBucket.count)
        count = await db.scalar(stmt)
    policy = scope.split(":", 1)[0]
    debug_print("rate-limit", f"{policy}: PostgreSQL count={count}/{limit}, window={seconds}s")
    if count > limit:
        logging.getLogger("merrycircle").info(
            json.dumps({"code": "RATE_LIMIT_BLOCKED", "operation": policy, "backend": "postgres"})
        )
        retry = max(1, bucket + seconds - int(now.timestamp()))
        if settings().environment == "development":
            print("Too many attempts, please try again")
        debug_print("rate-limit", f"{policy}: BLOCKED by PostgreSQL; retry in {retry}s")
        raise DomainError(
            "RATE_LIMITED", "Too many attempts. Please try again later.", 429, {"retry_after_seconds": retry}
        )
    # PostgreSQL is always checked first: Redis loss/restart cannot reset its budget.
    if time.monotonic() >= next_cleanup:
        async with rate_session_factory()() as db, db.begin():
            old = (
                select(RateBucket.key, RateBucket.bucket)
                .where(RateBucket.bucket < int(now.timestamp()) - 2 * 86400)
                .limit(2000)
            )
            await db.execute(delete(RateBucket).where(tuple_(RateBucket.key, RateBucket.bucket).in_(old)))
        next_cleanup = time.monotonic() + 60
    retry = await public_cache.execute(
        TOKEN_BUCKET, 1, f"merrycircle:{settings().environment}:rate:v1:{digest(scope)}", limit, seconds
    )
    if retry:
        logging.getLogger("merrycircle").info(
            json.dumps({"code": "RATE_LIMIT_BLOCKED", "operation": policy, "backend": "redis"})
        )
        debug_print("rate-limit", f"{policy}: BLOCKED by Redis; retry in {int(retry)}s")
        raise DomainError(
            "RATE_LIMITED",
            "Too many attempts. Please try again later.",
            429,
            {"retry_after_seconds": int(retry)},
        )
    logging.getLogger("merrycircle").info(
        json.dumps(
            {
                "code": "RATE_LIMIT_POSTGRES_ONLY" if retry is None else "RATE_LIMIT_ALLOWED",
                "operation": policy,
                "backend": "postgres" if retry is None else "postgres_and_redis",
            }
        )
    )
    debug_print(
        "rate-limit",
        f"{policy}: ALLOWED; Redis {'unavailable/disabled, PostgreSQL active' if retry is None else 'token consumed'}",
    )
