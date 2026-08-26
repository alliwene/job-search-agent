UV_CACHE_DIR ?= /tmp/job-notifier-uv-cache
UV := env UV_CACHE_DIR=$(UV_CACHE_DIR) uv

.PHONY: install format lint typecheck test test-unit test-integration check db-upgrade run

install:
	$(UV) sync --locked

format:
	$(UV) run ruff check . --fix
	$(UV) run ruff format .

lint:
	$(UV) run ruff format --check .
	$(UV) run ruff check .

typecheck:
	$(UV) run ty check src tests migrations

test:
	$(UV) run pytest -m "not live"

test-unit:
	$(UV) run pytest tests/unit

test-integration:
	$(UV) run pytest tests/integration

check: lint typecheck test

db-upgrade:
	$(UV) run alembic upgrade head

run:
	$(UV) run job-notifier

