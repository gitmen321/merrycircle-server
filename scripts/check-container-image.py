"""Run only inside the CI-built image; never starts a Docker daemon itself."""

import importlib.util
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

from app.services.health import required_schema_revision

assert os.getuid() == 10001, "The container must not run as root"
assert sys.prefix == "/opt/venv", "Use the locked production virtual environment"
assert importlib.util.find_spec("pytest") is None, "Development dependencies must not ship"
assert shutil.which("uv") is None, "The dependency installer belongs in the build stage"
for relative in (".git", ".env", "docker.env.example", "tests", "docs", "uv.lock"):
    assert not Path("/app", relative).exists(), "Unexpected build-only/private artifact"
for path in Path("/app").rglob("*"):
    name = path.name
    assert not (name.startswith(".env") or name.endswith(".env") or ".env." in name), (
        "Environment files must not ship"
    )
assert required_schema_revision(), "Migration sources are required for readiness"
assert Path("/app/migrations/env.py").exists()
try:
    Path("/app/container-write-probe").touch()
except PermissionError:
    pass
except OSError:
    pass  # read-only root filesystem
else:
    raise AssertionError("Application source must not be writable")

port = int(os.environ["PORT"])
with urllib.request.urlopen(f"http://127.0.0.1:{port}/health/live", timeout=3) as response:
    assert response.status == 200
    assert json.load(response) == {"status": "ok", "service": "MerryCircle"}
try:
    urllib.request.urlopen(f"http://127.0.0.1:{port}/health/ready", timeout=7)
except urllib.error.HTTPError as error:
    assert error.code == 503  # No database credentials are supplied to the image smoke job.
    assert json.load(error) == {"status": "not_ready"}
else:
    raise AssertionError("Readiness must fail safely without a configured database")
print("Non-root image, private-file exclusion, read-only source and HTTP probes passed")
