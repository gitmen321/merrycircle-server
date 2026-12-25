"""Console diagnostics for local development; never pass secrets or user data."""

from app.core.config import settings


def debug_print(component: str, message: str):
    if settings().environment == "development":
        print(f"[{component}] {message}", flush=True)
