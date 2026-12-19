from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.core.errors import DomainError
from app.domain.rules import fee_paise, gift_cycle, validate_event
from app.schemas.api import EventDraft, Registration


@pytest.mark.parametrize("size", [2, 3, 4, 40, 50, 100])
def test_gift_cycle_is_bijection_without_self(size):
    ids = list(range(size))
    for _ in range(20):
        pairs = gift_cycle(ids)
        assert sorted(a for a, _ in pairs) == ids
        assert sorted(b for _, b in pairs) == ids
        assert all(a != b for a, b in pairs)


def test_draw_requires_two():
    with pytest.raises(DomainError):
        gift_cycle([1])


@pytest.mark.parametrize(
    "ticket,bps,expected", [(10000, 0, 0), (10000, 500, 500), (1, 5000, 1), (99, 500, 5)]
)
def test_integer_fee_rounding(ticket, bps, expected):
    assert fee_paise(ticket, bps) == expected


def test_no_public_admin_or_demographic_registration_fields():
    with pytest.raises(ValidationError):
        Registration(
            email="a@example.com",
            password="a-long-password",
            display_name="A",
            adult_attested=True,
            is_admin=True,
        )


def test_timezone_offsets_and_safe_theme_required():
    with pytest.raises(ValidationError):
        EventDraft(starts_at="2026-12-25T18:30:00")
    with pytest.raises(ValidationError):
        EventDraft(theme="<script>")
    assert EventDraft().theme == "custom"


def test_timing_validation():
    now = datetime.now(UTC)
    event = SimpleNamespace(
        capacity=20,
        starts_at=now,
        ends_at=now - timedelta(hours=1),
        booking_deadline=now,
        cancellation_deadline=now,
        gift_enabled=False,
    )
    with pytest.raises(DomainError, match="INVALID_TIMING"):
        validate_event(event, None, now)


def test_configuration_rejects_local_or_unencrypted_databases():
    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="postgresql+psycopg://u:p@localhost/db?sslmode=require")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="postgresql+psycopg://u:p@cloud.supabase.co/db")
