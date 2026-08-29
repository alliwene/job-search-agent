# Job Search Agent

Production-oriented foundation for a multi-user job intelligence and notification system. The
implementation follows `build_spec.md` phase by phase; this revision implements Phases 1 through 3.

## Phase 1 capabilities

- Python 3.13 project managed by `uv` with a committed lock file.
- Central, validated Pydantic settings with no application-level `os.getenv` calls.
- Strongly typed, immutable domain models and provider/repository protocols.
- Async SQLAlchemy engine/session lifecycle and an explicit unit-of-work contract.
- Alembic configuration plus the first migration for the multi-user ownership boundary.
- Structured JSON logging with request/run context held in `ContextVar` values.
- Ruff, ty, and pytest quality gates exposed through `make check`.

Search, scoring, LangGraph, scheduling, notifications, and the FastAPI management surface belong to
later phases and are intentionally not stubbed with fake behavior.

## Phase 2 capabilities

- Bounded PDF, plain-text, and Markdown resume ingestion without persisting raw upload bytes.
- Bounded personal-website ingestion with explicit redirect handling, retries, content limits,
  visible-text extraction, and rejection of non-public network targets.
- Pydantic-validated structured profile extraction through the OpenAI Responses API.
- Independently persisted, provenance-rich resume, website, and manual profile sources.
- Deterministic merge precedence: manual facts, then resume facts, then website facts; explicit list
  fields such as skills are unioned without losing precedence.
- Search preferences kept separate from professional facts.
- Immutable candidate-profile versions, with exact processing-pipeline fingerprints so unchanged
  inputs reuse prior extraction results.
- Failed website refreshes preserve the last successful source and return a non-fatal warning.

## Phase 3 capabilities

- Provider-neutral `JobSearchProvider` protocol and a deterministic registry with enabled, priority,
  timeout, per-call result, country, and minimum-interval policies.
- Working Adzuna search adapter with explicit HTTP deadlines, validated response schemas, bounded
  output, and typed timeout/request/response failures.
- `JobSearchService` orchestration that searches enabled providers concurrently and isolates
  individual provider failures.
- Canonical normalization for titles, locations, descriptions, employment metadata, salaries, work
  arrangements, and URLs; tracking parameters and fragments are removed deterministically.
- Stable job identity and content fingerprints.
- Conservative deduplication within a run and against caller-supplied historical canonical jobs,
  preserving the reason and canonical-job mapping for every duplicate.
- Reusable provider contract tests that do not call a live external service.

## Local setup

Prerequisites are Python 3.13+, `uv`, and PostgreSQL for migration/integration work.

```bash
cp .env.example .env
make install
make check
```

For profile extraction, also set `OPENAI_API_KEY` and `PROFILE_EXTRACTION_MODEL` in `.env`. The model
must support Structured Outputs. The adapter disables provider-side response storage for these
requests.

To enable the initial search provider, register for Adzuna API credentials and set:

```dotenv
ADZUNA_ENABLED=true
ADZUNA_APP_ID=your-app-id
ADZUNA_APP_KEY=your-app-key
ADZUNA_COUNTRY=GB
```

Provider result limits, priority, request timeout, and minimum call interval are configured through
the remaining search variables in `.env.example`.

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

## Personalization boundary

`job_notifier.personalization.create_personalization_service` is the production composition entry
point. It owns the HTTP and OpenAI clients and yields `PersonalizationService`, whose
`personalize(...)` operation accepts any combination of a resume, one or more website URLs, manual
professional facts, and explicit search preferences. A user row must already exist before that
operation runs.

Profile-source history is append-only. One active record is maintained per source slot (the resume,
manual facts, or a canonical website URL), and every material merged-content or provenance change
creates the next immutable candidate-profile version.

## Search boundary

`job_notifier.search.create_job_search_service` owns provider HTTP clients and yields the
provider-neutral `JobSearchService`. The service returns canonical jobs, provider outcomes,
normalization failures, and duplicate mappings without leaking Adzuna response types into the
application layer.

Phase 3 can deduplicate against historical jobs supplied by a caller. Persisting search runs,
provider runs, canonical jobs, and observations is intentionally reserved for Phase 5 of the build
spec.

## Database ownership boundary

Every user-owned repository method includes `user_id`; callers cannot fetch a profile, job, run,
schedule, or notification by an entity identifier alone. Phase 1 provides the contracts and a
transactional SQLAlchemy unit of work. Phase 2 adds concrete profile-source, candidate-profile
version, and search-preference repositories; later phases add their own schemas incrementally.

## Commands

```text
make install           install exactly from uv.lock
make format            auto-fix and format
make lint              check Ruff formatting and lint rules
make typecheck         run ty over production and test code
make test              run all non-live tests
make test-unit         run unit tests only
make test-integration  run integration tests only
make check             run all formatting, lint, type, and non-live test gates
make db-upgrade        apply Alembic migrations
make run               run the foundation smoke entry point
```
