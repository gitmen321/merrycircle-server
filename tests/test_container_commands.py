"""Validate container launch behavior without Docker or local database services."""

import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def load_script(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


entrypoint = load_script("container-entrypoint")
healthcheck = load_script("container-healthcheck")


@pytest.mark.parametrize("port", ["0", "65536", "invalid", "8000; echo unsafe"])
def test_api_rejects_invalid_ports_without_echoing_the_input(port):
    with pytest.raises(ValueError, match="PORT must be an integer") as caught:
        entrypoint.command(["api"], {"PORT": port})
    assert str(caught.value) == "PORT must be an integer between 1 and 65535"


def test_api_launch_has_one_process_trusted_proxy_policy_and_no_automatic_migration():
    arguments = entrypoint.command(["api"], {"PORT": "8765"})
    assert arguments[:4] == [sys.executable, "-m", "uvicorn", "app.main:app"]
    assert arguments[arguments.index("--port") + 1] == "8765"
    assert arguments[arguments.index("--workers") + 1] == "1"
    assert "--no-proxy-headers" in arguments
    assert "alembic" not in arguments


def test_migrations_require_explicit_operator_credentials():
    with pytest.raises(ValueError, match="separate MIGRATION_DATABASE_URL"):
        entrypoint.command(["migrate"], {"DATABASE_URL": "runtime-credentials-only"})
    assert entrypoint.command(["migrate", "current"], {"MIGRATION_DATABASE_URL": "operator-only"}) == [
        sys.executable,
        "-m",
        "alembic",
        "current",
    ]
    assert entrypoint.command(["worker"], {}) == [sys.executable, "-m", "app.worker"]
    assert entrypoint.command(["cli", "--help"], {}) == [sys.executable, "-m", "app.cli", "--help"]


@pytest.mark.parametrize("arguments", [["unknown"], ["api", "--workers", "8"], ["worker", "unexpected"]])
def test_process_selection_does_not_accept_arbitrary_shell_commands(arguments):
    with pytest.raises(ValueError):
        entrypoint.command(arguments, {})


def test_entrypoint_executes_python_directly_without_a_shell(monkeypatch):
    calls = []
    monkeypatch.setattr(sys, "argv", ["container-entrypoint.py", "worker"])
    monkeypatch.setattr(
        entrypoint.os, "execv", lambda executable, arguments: calls.append((executable, arguments))
    )
    entrypoint.main()
    assert calls == [(sys.executable, [sys.executable, "-m", "app.worker"])]


def test_health_probe_checks_its_own_port_and_application_identity(monkeypatch):
    urls = []

    class Response(io.BytesIO):
        status = 200

    def open_url(url, timeout):
        urls.append((url, timeout))
        return Response(json.dumps({"status": "ok", "service": "MerryCircle"}).encode())

    monkeypatch.setenv("PORT", "8765")
    monkeypatch.setattr(healthcheck.urllib.request, "urlopen", open_url)
    assert healthcheck.main() == 0
    assert urls == [("http://127.0.0.1:8765/health/live", 2)]
    monkeypatch.setattr(
        healthcheck.urllib.request,
        "urlopen",
        lambda *args, **kwargs: Response(b'{"status":"ok","service":"other"}'),
    )
    assert healthcheck.main() == 1


def test_health_probe_returns_failure_when_the_api_is_unreachable(monkeypatch):
    def unavailable(*args, **kwargs):
        raise ConnectionError("synthetic unavailable API")

    monkeypatch.setattr(healthcheck.urllib.request, "urlopen", unavailable)
    assert healthcheck.main() == 1
