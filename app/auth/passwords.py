import asyncio
import hashlib

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)


hash_slots = asyncio.Semaphore(2)


def digest(value: str):
    return hashlib.sha256(value.encode()).hexdigest()


async def password_hash(password: str):
    async with hash_slots:
        return await asyncio.to_thread(hasher.hash, password)


async def password_valid(stored: str, password: str):
    try:
        async with hash_slots:
            return await asyncio.to_thread(hasher.verify, stored, password)
    except (VerificationError, InvalidHashError):
        return False
