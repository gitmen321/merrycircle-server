# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.12-slim-bookworm AS dependencies
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /build
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim-bookworm AS runtime
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    LOG_TO_STDOUT=true \
    RUN_WORKER_IN_API=false \
    PORT=8000
RUN groupadd --gid 10001 merrycircle \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin merrycircle \
    && mkdir -p /app/.local \
    && chown merrycircle:merrycircle /app/.local
WORKDIR /app
COPY --from=dependencies /opt/venv /opt/venv
COPY app/ ./app/
COPY migrations/ ./migrations/
COPY alembic.ini ./
COPY scripts/container-entrypoint.py /usr/local/bin/merrycircle-entrypoint.py
COPY scripts/container-healthcheck.py /usr/local/bin/merrycircle-healthcheck.py
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=4s --start-period=15s --retries=3 \
    CMD ["/opt/venv/bin/python", "/usr/local/bin/merrycircle-healthcheck.py"]
ENTRYPOINT ["/opt/venv/bin/python", "/usr/local/bin/merrycircle-entrypoint.py"]
CMD ["api"]
