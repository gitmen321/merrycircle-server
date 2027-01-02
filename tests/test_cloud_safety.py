"""Verify test isolation without creating a database connection."""

import pytest
from sqlalchemy import create_engine, event

from tests.cloud_safety import TEST_SCHEMA_MAP, check_test_statement, protect_test_engine


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT * FROM merrycircle.users",
        'UPDATE "merrycircle"."events" SET suspended=true',
        "DROP SCHEMA merrycircle CASCADE",
        "DO $$ BEGIN DELETE FROM MERRYCIRCLE.sessions; END $$",
    ],
)
def test_test_sql_guard_rejects_application_schema(statement):
    with pytest.raises(RuntimeError, match="cannot address the application schema") as error:
        check_test_statement(None, None, statement, {"private": "not-for-logs"}, None, False)
    assert statement not in str(error.value)
    assert "not-for-logs" not in str(error.value)


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT * FROM merrycircle_test.users",
        'CREATE TABLE "merrycircle_test"."example" (id integer)',
        "SELECT clock_timestamp()",
        "SELECT * FROM pg_catalog.pg_class",
    ],
)
def test_test_sql_guard_allows_isolated_schema_and_system_metadata(statement):
    check_test_statement(None, None, statement, (), None, False)


def test_test_engine_must_have_the_exact_schema_translation_before_use():
    # Engine construction is lazy: no network connection or database is opened.
    engine = create_engine("postgresql+psycopg://unused.invalid/postgres")
    try:
        with pytest.raises(RuntimeError, match="fixed isolated schema mapping"):
            protect_test_engine(engine)
        mapped = engine.execution_options(schema_translate_map=TEST_SCHEMA_MAP)
        protect_test_engine(mapped)
        assert event.contains(mapped, "before_cursor_execute", check_test_statement)
    finally:
        engine.dispose()
