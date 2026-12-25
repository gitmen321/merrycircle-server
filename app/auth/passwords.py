import asyncio
import hashlib

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.errors import DomainError

hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
DUMMY_PASSWORD_HASH = hasher.hash("merrycircle-unknown-account-placeholder")


hash_slots = asyncio.Semaphore(2)


def digest(value: str):
    return hashlib.sha256(value.encode()).hexdigest()


async def password_hash(password: str):
    return await _password_work(hasher.hash, password)


async def _password_work(function, *args):
    try:
        await asyncio.wait_for(hash_slots.acquire(), timeout=1)
    except TimeoutError:
        raise DomainError(
            "AUTH_BUSY", "Sign-in is busy. Please try again shortly.", 503, {"retry_after_seconds": 2}
        ) from None
    task = asyncio.create_task(asyncio.to_thread(function, *args))

    def finished(result):
        # Cancelling an HTTP request does not stop its password worker thread.
        # Keep its slot occupied until that thread has actually finished.
        hash_slots.release()
        if not result.cancelled():
            result.exception()

    task.add_done_callback(finished)
    return await asyncio.shield(task)


async def password_valid(stored: str, password: str):
    try:
        return await _password_work(hasher.verify, stored, password)
    except (VerificationError, InvalidHashError):
        return False
