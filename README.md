# Job Search Agent

Production-oriented foundation for a multi-user job intelligence and notification system. The
implementation follows `build_spec.md` phase by phase; this revision implements Phase 1 only.

## Phase 1 capabilities

- Python 3.13 project managed by `uv` with a committed lock file.
- Central, validated Pydantic settings with no application-level `os.getenv` calls.
- Strongly typed, immutable domain models and provider/repository protocols.
- Async SQLAlchemy engine/session lifecycle and an explicit unit-of-work contract.
- Alembic configuration plus the first migration for the multi-user ownership boundary.
- Structured JSON logging with request/run context held in `ContextVar` values.
- Ruff, ty, and pytest quality gates exposed through `make check`.

Search, personalization ingestion, scoring, LangGraph, scheduling, notifications, and the FastAPI
management surface belong to later phases and are intentionally not stubbed with fake behavior.

## Local setup

Prerequisites are Python 3.13+, `uv`, and PostgreSQL for migration/integration work.

```bash
cp .env.example .env
make install
make check
```

Set `DATABASE_URL` in `.env`, create the database, then apply the schema:

```bash
make db-upgrade
```

The baseline executable validates settings and emits a structured readiness log:

```bash
make run
```

Application code never creates production tables on startup. Schema changes must be captured in
an Alembic revision and checked into source control.

Migration files use `YYYY-MM-DD_<12-character revision>_<snake_case_description>.py`; this is
enforced for newly generated revisions by the Alembic `file_template` setting.

## Configuration

`job_notifier.config.Settings` is the configuration root. Its nested settings objects read the flat
environment variables documented in `.env.example`. Secret fields use Pydantic `SecretStr`, and
their values are never included in normal model representations or logs.

## Database ownership boundary

Every user-owned repository method includes `user_id`; callers cannot fetch a profile, job, run,
schedule, or notification by an entity identifier alone. Phase 1 provides the contracts and a
transactional SQLAlchemy unit of work. Later phases will add concrete repositories as their schemas
are introduced.

## Commands

```text
make install           install exactly from uv.lock
make format            auto-fix and format
make lint              check Ruff formatting and lint rules
make typecheck         run ty over production and test code
make test              run all non-live tests
make test-unit         run unit tests only
make test-integration  run integration tests only
make check             run every Phase 1 acceptance gate
make db-upgrade        apply Alembic migrations
make run               run the foundation smoke entry point
```
