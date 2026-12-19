from sqlalchemy.dialects.postgresql import insert

from app.auth.passwords import digest
from app.core.errors import require
from app.database.connection import clock, rate_session_factory
from app.database.models import RateBucket


async def rate_limit(scope: str, limit: int, seconds: int):
    # Own transaction: failed login/validation must not roll back the attempt counter.
    async with rate_session_factory()() as db, db.begin():
        now = await clock(db)
        bucket = int(now.timestamp()) // seconds * seconds
        stmt = insert(RateBucket).values(key=digest(scope), bucket=bucket, count=1)
        stmt = stmt.on_conflict_do_update(
            index_elements=["key", "bucket"], set_={"count": RateBucket.count + 1}
        ).returning(RateBucket.count)
        count = await db.scalar(stmt)
    require(count <= limit, "RATE_LIMITED", "Too many attempts. Please try again later.", 429)
