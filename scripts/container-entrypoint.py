"""Select one backend process; migrations and operator actions are explicit."""

import os
import sys
from collections.abc import Mapping, Sequence


def command(arguments: Sequence[str], environment: Mapping[str, str]) -> list[str]:
    mode, *extra = arguments or ["api"]
    if mode == "api":
        if extra:
            raise ValueError("The API command does not accept extra arguments")
        try:
            port = int(environment.get("PORT", "8000"))
        except ValueError:
            raise ValueError("PORT must be an integer between 1 and 65535") from None
        if not 1 <= port <= 65535:
            raise ValueError("PORT must be an integer between 1 and 65535")
        return [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "0.0.0.0",
            "--port",
            str(port),
            "--workers",
            "1",
            "--no-access-log",
            "--no-proxy-headers",
        ]
    if mode == "worker":
        if extra:
            raise ValueError("The worker command does not accept extra arguments")
        return [sys.executable, "-m", "app.worker"]
    if mode == "migrate":
        if not environment.get("MIGRATION_DATABASE_URL", "").strip():
            raise ValueError("Migrations require a separate MIGRATION_DATABASE_URL")
        return [sys.executable, "-m", "alembic", *(extra or ["upgrade", "head"])]
    if mode == "cli":
        return [sys.executable, "-m", "app.cli", *extra]
    raise ValueError("Choose api, worker, migrate, or cli")


def main():
    try:
        arguments = command(sys.argv[1:], os.environ)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    # exec preserves shutdown signals and does not invoke a shell.
    os.execv(arguments[0], arguments)


if __name__ == "__main__":
    raise SystemExit(main())
