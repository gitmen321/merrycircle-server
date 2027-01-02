"""Fail closed if an integration-test engine addresses the application schema."""

import re

from sqlalchemy import event

TEST_SCHEMA_MAP = {"merrycircle": "merrycircle_test"}
APPLICATION_SCHEMA = re.compile(r"(?<![\w])merrycircle(?![\w])", re.IGNORECASE)


def check_test_statement(connection, cursor, statement, parameters, context, executemany):
    # Deliberately conservative, including qualified SQL inside migration bodies.
    # Never include SQL/parameters in the error: they can contain private values.
    if APPLICATION_SCHEMA.search(statement):
        raise RuntimeError("Cloud tests cannot address the application schema")


def protect_test_engine(engine):
    if engine.get_execution_options().get("schema_translate_map") != {"merrycircle": "merrycircle_test"}:
        raise RuntimeError("Cloud tests require the fixed isolated schema mapping")
    event.listen(engine, "before_cursor_execute", check_test_statement)
