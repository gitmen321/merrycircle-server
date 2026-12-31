"""Executable boundaries for the modular monolith, independent of cloud services."""

import ast
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import Enum
from pathlib import Path
from uuid import uuid4

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from app.controllers.organizers import OrganizersController
from app.domain.context import Context
from app.domain.serialization import json_value
from app.repositories.base import BaseRepository
from app.repositories.bookings import BookingsRepository
from app.repositories.events import EventsRepository

ROOT = Path(__file__).resolve().parents[1] / "app"


def imports(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
        elif isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)


def test_service_layer_has_no_http_sql_or_rate_limiter_dependencies():
    forbidden = (
        "fastapi",
        "starlette",
        "sqlalchemy",
        "redis",
        "app.controllers",
        "app.routes",
        "app.core.rate_limit",
        "app.core.client_identity",
    )
    for file in (ROOT / "services").glob("*.py"):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for module in imports(tree):
            assert not module.startswith(forbidden), (file.name, module)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in {"execute", "scalar", "scalars", "commit", "rollback"}, (
                    file.name,
                    node.lineno,
                )


def test_queries_stay_out_of_routes_controllers_commands_and_workers():
    for folder in ("routes", "controllers", "commands", "jobs", "auth"):
        for file in (ROOT / folder).glob("*.py"):
            tree = ast.parse(file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    assert node.func.attr not in {"execute", "scalar", "scalars", "commit", "rollback"}, (
                        file,
                        node.lineno,
                    )
            for module in imports(tree):
                if folder == "routes":
                    assert not module.startswith(("app.repositories", "sqlalchemy")), (file.name, module)


def test_repositories_do_not_depend_on_transport_or_business_services():
    for file in (ROOT / "repositories").glob("*.py"):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for module in imports(tree):
            assert not module.startswith(
                ("fastapi", "starlette", "app.services", "app.controllers", "app.routes")
            ), (file.name, module)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in {"commit", "rollback"}, (file.name, node.lineno)


def test_controller_dependencies_cannot_shadow_handler_methods():
    for file in (ROOT / "controllers").glob("*.py"):
        for cls in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if not isinstance(cls, ast.ClassDef):
                continue
            methods = {
                node.name for node in cls.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            for node in ast.walk(cls):
                if (
                    isinstance(node, ast.Attribute)
                    and isinstance(node.ctx, ast.Store)
                    and isinstance(node.value, ast.Name)
                    and node.value.id == "self"
                ):
                    assert node.attr not in methods, (file.name, node.attr)


def test_feature_repositories_share_one_request_session():
    session = object()
    controller = OrganizersController(session, Context(None, None, "web"))
    events = controller.events_service.repository
    bookings = controller.bookings_service.repository
    assert isinstance(events, EventsRepository)
    assert isinstance(bookings, BookingsRepository)
    assert events._session is bookings._session is session
    # Shared access/idempotency helpers adapt the repository, never open another transaction.
    assert BaseRepository.coerce(events) is events
    assert BookingsRepository.coerce(events)._session is session


def test_domain_json_preserves_existing_idempotency_fingerprints():
    class Choice(str, Enum):
        COFFEE = "coffee"

    class Input(BaseModel):
        name: str = Field(alias="display_name")
        at: datetime

    value = {
        "id": uuid4(),
        "raw_at": datetime(2026, 12, 31, tzinfo=UTC),
        "duration": timedelta(minutes=5),
        "decimal": Decimal("1.50"),
        "price": 1200,
        "theme": Choice.COFFEE,
        "nested": Input(display_name="Guest", at=datetime(2026, 12, 31, tzinfo=UTC)),
        "optional": None,
        "values": (1, 2),
    }
    assert json_value(value) == jsonable_encoder(value)
    # Current request DTOs use integer paise, never Decimal, for money.
    assert json_value({"amount_paise": 1200})["amount_paise"] == 1200


def test_service_repository_calls_resolve_after_refactoring():
    base = {
        node.name
        for node in ast.walk(ast.parse((ROOT / "repositories/base.py").read_text()))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for file in (ROOT / "services").glob("*.py"):
        repository = ROOT / "repositories" / file.name
        if not repository.exists():
            continue
        methods = base | {
            node.name
            for node in ast.walk(ast.parse(repository.read_text()))
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        for node in ast.walk(ast.parse(file.read_text())):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and ast.unparse(node.func.value) in {"repository", "self.repository"}
            ):
                assert node.func.attr in methods, (file.name, node.lineno, node.func.attr)
