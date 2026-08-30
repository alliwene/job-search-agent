# syntax=docker/dockerfile:1.7

FROM python:3.13.7-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:0.11.6 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,id=job-notifier-uv,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

COPY src ./src
RUN --mount=type=cache,id=job-notifier-uv,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable


FROM python:3.13.7-slim-bookworm AS runtime

RUN groupadd --system job-notifier \
    && useradd --system --gid job-notifier --home-dir /nonexistent job-notifier

WORKDIR /app
COPY --from=builder --chown=job-notifier:job-notifier /app/.venv /app/.venv
COPY --chown=job-notifier:job-notifier alembic.ini ./alembic.ini
COPY --chown=job-notifier:job-notifier migrations ./migrations

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    API_HOST=0.0.0.0 \
    PORT=8000

USER job-notifier
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${PORT:-8000}/health/live', timeout=2)" || exit 1

CMD ["job-notifier", "api"]
