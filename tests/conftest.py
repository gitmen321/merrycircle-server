import asyncio
import secrets
import sys
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import create_engine, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth.passwords import digest, hasher
from app.core import rate_limit as rate_limits
from app.core.config import settings
from app.database.connection import Base, database
from app.database.models import Event, Organizer, Session, User, Venue
from app.main import app
from tests.cloud_safety import TEST_SCHEMA_MAP, protect_test_engine


@pytest.fixture(autouse=True)
def isolate_redis(monkeypatch, request):
    if request.node.name != "test_live_redis_expiry_lru_invalidation_and_token_bucket":
        from pydantic import SecretStr

        monkeypatch.setattr(settings(), "redis_url", SecretStr(""))


def pytest_asyncio_loop_factories():
    return {"selector": asyncio.SelectorEventLoop if sys.platform == "win32" else asyncio.new_event_loop}


@pytest.fixture(scope="session")
def prepared_cloud_schema():
    import os

    if os.environ.get("TEST_DATABASE_CONFIRM_ISOLATED") != "true":
        pytest.skip("Set TEST_DATABASE_CONFIRM_ISOLATED=true to use the dedicated merrycircle_test schema")
    url = os.environ.get("TEST_DATABASE_URL") or settings().migration_database_url
    if not url or ".supabase.co" not in url:
        pytest.skip("A real Supabase PostgreSQL migration connection is required")
    # Only this hardcoded test schema is reset; application schema is never dropped.
    engine = create_engine(
        url,
        hide_parameters=True,
        execution_options={"schema_translate_map": TEST_SCHEMA_MAP},
    )
    protect_test_engine(engine)
    with engine.begin() as connection:
        Base.metadata.drop_all(connection)
        Base.metadata.create_all(connection)
    engine.dispose()
    return url


@pytest_asyncio.fixture
async def factory(prepared_cloud_schema, monkeypatch):
    from cryptography.fernet import Fernet
    from pydantic import SecretStr

    monkeypatch.setattr(settings(), "admin_mfa_encryption_key", SecretStr(Fernet.generate_key().decode()))
    monkeypatch.setattr(settings(), "allowed_origins", ["http://localhost:5173"])
    monkeypatch.setattr(settings(), "admin_allowed_origins", ["http://localhost:5174"])
    monkeypatch.setattr(settings(), "secret_key", secrets.token_urlsafe(48))
    options = {"schema_translate_map": TEST_SCHEMA_MAP}
    # Inventory races must reach their database state checks even on a slow
    # hosted CI connection. SQLAlchemy's default 30s queue wait conflated pool
    # admission with overselling when 12 callers competed for 8 test connections.
    # This is test-only: production retains its bounded 5s admission timeout.
    engine = create_async_engine(
        prepared_cloud_schema,
        pool_size=8,
        max_overflow=0,
        pool_timeout=120,
        hide_parameters=True,
        execution_options=options,
    )
    rate_engine = create_async_engine(
        prepared_cloud_schema,
        pool_size=1,
        max_overflow=0,
        pool_timeout=120,
        hide_parameters=True,
        execution_options=options,
    )
    protect_test_engine(engine.sync_engine)
    protect_test_engine(rate_engine.sync_engine)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    rate_factory = async_sessionmaker(rate_engine, expire_on_commit=False)

    async def test_database():
        async with factory() as db, db.begin():
            yield db

    app.dependency_overrides[database] = test_database
    monkeypatch.setattr(rate_limits, "rate_session_factory", lambda: rate_factory)
    yield factory
    app.dependency_overrides.clear()
    await engine.dispose()
    await rate_engine.dispose()


@pytest_asyncio.fixture
async def world(factory):
    now = datetime.now(UTC)
    users = [
        User(
            email=f"{uuid4().hex}@example.com",
            display_name=f"Tester {i}",
            password_hash=hasher.hash("test-password-long"),
            is_admin=i == 3,
        )
        for i in range(4)
    ]
    async with factory() as db, db.begin():
        import pyotp

        from app.auth.mfa import encrypt_secret

        # The isolated schema persists across tests; reuse its sole admin principal.
        existing = await db.scalar(select(User).where(User.is_admin.is_(True)))
        if existing:
            existing.email, existing.password_hash = users[3].email, users[3].password_hash
            existing.suspended = False
            users[3] = existing
        users[3].admin_mfa_secret = encrypt_secret(pyotp.random_base32())
        users[3].admin_mfa_last_step = 0
        users[3].admin_mfa_version = (users[3].admin_mfa_version or 0) + 1
        db.add_all(users)
        await db.flush()
        db.add(
            Organizer(
                user_id=users[0].id,
                city="Test City",
                contact_email=users[0].email,
                description="Welcoming host",
                review_status="VERIFIED",
            )
        )
        event = Event(
            owner_id=users[0].id,
            title="Cloud test circle",
            description="A test gathering",
            city="Test City",
            status="PUBLISHED",
            visibility="PUBLIC",
            theme="coffee",
            starts_at=now + timedelta(days=3),
            ends_at=now + timedelta(days=3, hours=2),
            booking_deadline=now + timedelta(days=2),
            cancellation_deadline=now + timedelta(days=3),
            capacity=1,
            ticket_price_paise=0,
            arrival_overview="A gentle hello and a seat",
            greeter_label="Host",
        )
        db.add(event)
        await db.flush()
        db.add(
            Venue(
                event_id=event.id,
                venue_type="PRIVATE_VENUE",
                name="Secret House",
                general_area="Test area",
                address="TOP SECRET ADDRESS",
                map_link="https://example.com/private-map",
                permission_confirmed=True,
            )
        )
    clients = []
    for user in users:
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        kind = "admin" if user.is_admin else "web"
        async with factory() as db, db.begin():
            db.add(
                Session(
                    user_id=user.id,
                    kind=kind,
                    token_hash=digest(token),
                    csrf_token=csrf,
                    expires_at=now + timedelta(hours=3),
                    mfa_version=user.admin_mfa_version if user.is_admin else None,
                )
            )
        cookies = httpx.Cookies()
        cookies.set("mc_admin" if kind == "admin" else "mc_web", token, domain="test.local", path="/api/v1")
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={
                "Origin": "http://localhost:5174" if user.is_admin else "http://localhost:5173",
                "X-CSRF-Token": csrf,
            },
            cookies=cookies,
        )
        clients.append(client)
    yield {
        "factory": factory,
        "users": users,
        "event": event,
        "host": clients[0],
        "a": clients[1],
        "b": clients[2],
        "admin": clients[3],
    }
    for client in clients:
        await client.aclose()
