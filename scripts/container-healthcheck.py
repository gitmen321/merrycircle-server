"""API liveness only; database readiness is a separate /health/ready probe."""

import json
import os
import urllib.error
import urllib.request


def main():
    try:
        port = int(os.environ.get("PORT", "8000"))
        if not 1 <= port <= 65535:
            return 1
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health/live", timeout=2) as response:
            payload = json.loads(response.read(1024))
            return int(
                response.status != 200
                or payload.get("status") != "ok"
                or payload.get("service") != "MerryCircle"
            )
    except (OSError, ValueError, TypeError, AttributeError, urllib.error.URLError):
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
