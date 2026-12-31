"""Exercise extracted operator persistence without running real operator commands."""

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.database.models import Booking, Session
from app.repositories.operators import OperatorRepository

pytestmark = pytest.mark.integration


async def test_operator_account_queries_and_session_revocation_are_scoped(world):
    admin, host = world["users"][3], world["users"][0]
    async with world["factory"]() as session, session.begin():
        repository = OperatorRepository(session)
        assert {row.id for row in await repository.administrators()} >= {admin.id}
        assert await repository.duplicate_realm_emails() == []
        assert (await repository.lock_administrator(admin.email)).id == admin.id
        assert await repository.lock_administrator(host.email) is None
        assert await repository.administrator_exists() is not None
        assert (await repository.recovery_account(host.email)).id == host.id
        assert await repository.recovery_account(admin.email) is None
        counts = await repository.attached_user_counts(host.id)
        assert counts["events"] >= 1
        assert counts["organizer_profiles"] >= 1
        await repository.revoke_sessions(admin.id)
    async with world["factory"]() as session:
        assert all(
            row.revoked
            for row in (await session.scalars(select(Session).where(Session.user_id == admin.id))).all()
        )
        assert any(
            not row.revoked
            for row in (await session.scalars(select(Session).where(Session.user_id == host.id))).all()
        )


async def test_demo_repository_detects_non_demo_activity_before_cleanup(world):
    batch = "refactor-" + uuid4().hex[:12]
    async with world["factory"]() as session, session.begin():
        repository = OperatorRepository(session)
        host = await repository.get(type(world["users"][0]), world["users"][0].id)
        host.seed_batch = batch
        event = await repository.get(type(world["event"]), world["event"].id)
        event.seed_batch = batch
        await repository.flush()
        assert await repository.seed_batch_exists(batch)
        assert [row.id for row in await repository.lock_demo_events(batch)] == [event.id]
        assert not await repository.demo_has_external_activity(batch, [event.id])
        repository.add(
            Booking(
                event_id=event.id,
                user_id=world["users"][1].id,
                state="CONFIRMED",
                ticket_paise=0,
                fee_paise=0,
                total_paise=0,
                display_reference=uuid4().hex[:12],
            )
        )
        await repository.flush()
        assert await repository.demo_has_external_activity(batch, [event.id])
        # The command's guard must refuse cleanup; no reset command is invoked here.
