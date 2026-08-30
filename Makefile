UV_CACHE_DIR ?= /tmp/job-notifier-uv-cache
UV := env UV_CACHE_DIR=$(UV_CACHE_DIR) uv

.PHONY: install format lint typecheck test test-unit test-integration check dev graph db-upgrade run api dispatch-due docker-build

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

dev:
	$(UV) run uvicorn job_notifier.api.app:create_app --factory --reload --host 127.0.0.1 --port 8000

graph:
	$(UV) run python -c "from job_notifier.graph import graph; print(graph.get_graph().draw_mermaid())"

db-upgrade:
	$(UV) run alembic upgrade head

run:
	$(UV) run job-notifier

api:
	$(UV) run job-notifier api --host 0.0.0.0 --port 8000

dispatch-due:
	$(UV) run job-notifier dispatch-due

docker-build:
	docker build --tag job-notifier:local .
