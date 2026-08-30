# Job Search Agent

Production-oriented foundation for a multi-user job intelligence and notification system. The
implementation follows `build_spec.md` phase by phase; this revision implements Phases 1 through 8.

## Phase 1 capabilities

- Python 3.13 project managed by `uv` with a committed lock file.
- Central, validated Pydantic settings with no application-level `os.getenv` calls.
- Strongly typed, immutable domain models and provider/repository protocols.
- Async SQLAlchemy engine/session lifecycle and an explicit unit-of-work contract.
- Alembic configuration plus the first migration for the multi-user ownership boundary.
- Structured JSON logging with request/run context held in `ContextVar` values.
- Ruff, ty, and pytest quality gates exposed through `make check`.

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

## Phase 4 capabilities

- Explainable hard filters for listing age, country, company, title, keyword, employment type,
  definite salary mismatch, work arrangement, and mandatory skills or keywords.
- Filter-first execution so rejected jobs never consume an LLM request.
- Pydantic-validated scoring through the OpenAI Responses API, with provider-side response storage
  disabled and model, prompt, and scoring-policy versions attached by application code.
- Configurable 100-point component weights and validation against every configured ceiling.
- Failure-isolated scoring with explicit per-job timeouts, a configurable concurrency bound, and a
  configurable per-run job limit.
- Deterministic ranking by score, recency, and canonical identity, followed by the user's minimum
  score and a configured result-volume limit.
- Deterministic fake-LLM golden cases; normal test runs make no live model calls.

## Phase 5 capabilities

- PostgreSQL history for search runs, generated queries, provider invocations, canonical jobs,
  observations, filter results, semantic evaluations, and notification intents.
- Composite ownership foreign keys from every user-owned child record back to its run, query, and
  provider invocation, backed by ownership-scoped repository reads.
- Canonical jobs retain their latest representation while immutable observations preserve the
  exact normalized listing snapshot seen during each discovery.
- Append-only evaluation history retains rank/selection state, component scores, recommendations,
  explanations, model names, prompt versions, scoring-policy versions, profile versions, and
  evaluation times.
- Transactional `SearchHistoryService` persistence with rollback on any invalid child record.
- Database-enforced notification idempotency and durable pending, sending, sent, and failed states.

## Phase 6 capabilities

- One reusable compiled `StateGraph` for every user, schedule, and manual run; per-run identity and
  dependencies enter through typed LangGraph runtime context rather than global or mutable state.
- Small JSON-safe graph state containing profile/job/notification references, routing status,
  timestamps, and warnings; full domain objects remain in a run-scoped artifact workspace.
- Structured OpenAI query generation with the versioned `generate_queries_v1` prompt, explicit
  provider-side storage disablement, duplicate removal, and system/user query caps.
- Real graph stages for search, normalization, deduplication, hard filtering, semantic scoring,
  deterministic ranking/selection, atomic history persistence, notification coordination, and
  final run status.
- Provider and per-job LLM failure isolation produces explainable `partial_success` runs; fatal
  profile, query, search, and persistence paths terminate safely.
- Persistence occurs while the run is `running` and before notification side effects; finalization
  transitions the durable summary to success, partial success, or failure and records notification
  counts.
- Routing tests compile and execute the graph with fake boundaries for no jobs, all filtered,
  selected/sent, already sent, partial provider failure, all-provider failure, partial scoring
  failure, and profile-loading failure.

## Phase 7 capabilities

- A process-level `JobSearchGraphRunner` creates one `job_search_run` LangSmith root trace around
  the reusable graph while keeping tracing disabled by default.
- The pre-generated `search_run_id` is also the LangSmith root trace ID and is persisted in
  `search_runs.langsmith_trace_id`, so PostgreSQL history, runtime context, logs, notifications, and
  traces share one correlation value.
- Root metadata carries only IDs, versions, environment, graph/configuration versions, and trigger
  type; tags are deliberately low-cardinality and exclude names and email addresses.
- Privacy-safe child spans cover structured query generation, profile extraction, semantic scoring,
  per-job scoring tasks, Adzuna searches, bounded website fetches, and notification delivery.
- OpenAI input, output, cached, and reasoning token counts are attached to LLM spans without
  retaining prompts, CV content, job descriptions, model narratives, or personal-site content.
- LangSmith client-level input and output hiding is enabled by default as a second privacy boundary,
  and non-live tests forcibly disable trace export.

## Phase 8 capabilities

- Multiple independent schedules per user are persisted with their original five-field cron
  expression and IANA timezone; `next_run_at` is calculated in UTC with DST-aware local-time rules.
- Owner-scoped create, list, read, update, enable/disable, and delete operations share a
  `ScheduleService` that will also back the authenticated Phase 9 API.
- The due dispatcher claims only enabled schedules belonging to active users using short
  transactions, `FOR UPDATE SKIP LOCKED`, and expiring claim leases.
- A scheduled occurrence derives a stable `search_run_id` from its schedule and due time. A worker
  retry detects an already-persisted run and advances the schedule without executing it twice.
- Scheduled and manual execution use the same `JobSearchRunExecutor`, graph, runtime context,
  persistence, tracing, and notification boundaries; neither path stores or refreshes a human
  Auth0 access token.
- Dispatch batches have configurable size, concurrency, execution timeout, and lease duration.
  Individual failures are isolated and released for retry without blocking other users.
- Trusted CLI commands provide deployment-time schedule bootstrapping, manual `run-now`, and the
  finite `dispatch-due` process intended for Railway Cron.

## Local setup

Prerequisites are Python 3.13+, `uv`, and PostgreSQL for migration/integration work.

```bash
cp .env.example .env
make install
make check
```

For profile extraction and graph query generation, also set `OPENAI_API_KEY`,
`PROFILE_EXTRACTION_MODEL`, and `QUERY_MODEL` in `.env`. The models must support Structured Outputs.
The adapters disable provider-side response storage for these requests.

To enable the initial search provider, register for Adzuna API credentials and set:

```dotenv
ADZUNA_ENABLED=true
ADZUNA_APP_ID=your-app-id
ADZUNA_APP_KEY=your-app-key
ADZUNA_COUNTRY=GB
```

Provider result limits, priority, request timeout, and minimum call interval are configured through
the remaining search variables in `.env.example`.

For semantic job scoring, set `SCORING_MODEL`. The component weights in `.env.example` must total
100. `MAX_SCORING_CONCURRENCY`, `MAX_JOBS_TO_SCORE_PER_RUN`, and `MAX_SELECTED_JOBS_PER_RUN` bound
model traffic and downstream notification volume.

LangSmith tracing is optional. Create a LangSmith API key, then enable it with:

```dotenv
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your-langsmith-api-key
LANGSMITH_PROJECT=job-notifier-dev
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
# Only required when the API key can access more than one workspace:
LANGSMITH_WORKSPACE_ID=
```

Keep `LANGSMITH_HIDE_INPUTS=true` and `LANGSMITH_HIDE_OUTPUTS=true` unless the trace-retention and
redaction policy has received a deliberate privacy review. Trace metadata remains useful for run
correlation, routing, status, counts, versions, and token usage while these controls are enabled.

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

## Schedule management and manual runs

Before the authenticated management API arrives in Phase 9, bootstrap schedules only from a
trusted shell using internal UUIDs already stored in PostgreSQL:

```bash
uv run job-notifier schedule create \
  --user-id 00000000-0000-0000-0000-000000000001 \
  --profile-id 00000000-0000-0000-0000-000000000002 \
  --timezone Africa/Lagos \
  --cron "0 9 * * 1"

uv run job-notifier schedule list \
  --user-id 00000000-0000-0000-0000-000000000001

uv run job-notifier schedule update \
  --user-id 00000000-0000-0000-0000-000000000001 \
  --schedule-id 00000000-0000-0000-0000-000000000003 \
  --disable

uv run job-notifier run-now \
  --user-id 00000000-0000-0000-0000-000000000001
```

The cron expression is evaluated in the named local timezone. The stored `next_run_at` is an aware
UTC instant and is recalculated when the timezone, cron expression, or enabled state changes.
Schedules reject six/seven-field expressions and impossible strict dates.

`run-now` is a trusted internal command. The public Phase 9 endpoint must resolve `user_id` from the
validated authenticated principal rather than accepting it from a request body.

## Railway cron dispatcher

Create a Railway Cron service from this repository with this start command:

```bash
uv run job-notifier dispatch-due
```

Configure Railway itself with a UTC polling cadence such as `*/5 * * * *`. That outer cron does not
encode any user's schedule; PostgreSQL remains the source of truth and the dispatcher selects rows
whose timezone-derived `next_run_at` is due. Each invocation handles at most
`SCHEDULER_BATCH_SIZE`, runs no more than `SCHEDULER_MAX_CONCURRENCY` workflows simultaneously, and
then closes tracing clients and the database pool before exiting.

Keep `SCHEDULER_CLAIM_LEASE_SECONDS` greater than `SCHEDULER_RUN_TIMEOUT_SECONDS`. Railway skips a
new cron invocation while the previous process is still active, so the dispatcher is deliberately
finite. A managed LangSmith cron can later call the same executor seam, but it must not replace the
PostgreSQL schedule source of truth.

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

Phase 3 can deduplicate against historical jobs supplied by a caller. Phase 5 now provides the
canonical-job and observation repositories needed to load that history and retain every new
discovery.

## Scoring boundary

`job_notifier.scoring.create_job_scoring_service` owns the OpenAI client and yields a
provider-neutral `JobScoringService`. Its `evaluate(...)` operation records one filter decision per
job, scores only eligible jobs, isolates per-job model failures, and returns ranked and selected
jobs. Phase 5 stores those filter decisions and evaluations with the profile, prompt, model, and
scoring-policy versions needed to explain historical results.

## Search-history boundary

`job_notifier.persistence.SearchHistoryService` commits a validated `SearchHistory` aggregate in
one transaction. The aggregate keeps every query, provider outcome, observed listing snapshot,
filter decision, and evaluation connected to its owning user and search run. Run summaries and
notification delivery states have explicit update operations; observations and evaluations remain
append-only.

## LangGraph boundary

`job_notifier.graph.graph` is compiled once and serves every user. Callers generate a
`search_run_id` before invocation and build a `RunContext` with
`job_notifier.graph.factory.create_run_context(...)`; scheduled and manual execution use the same
graph and differ only in their runtime identifiers and trigger type.

The production context factory owns the query, search, and scoring clients for one invocation. A
notification coordinator is optional at composition time; when selected jobs exist without one,
the run finalizes as `partial_success` instead of pretending delivery occurred. Phase 6 keeps that
boundary channel-neutral so a later email adapter does not require a graph redesign.

To validate the graph topology locally and print its Mermaid representation:

```bash
make graph
```

Production invocation is asynchronous and goes through the observable runner:

```python
from job_notifier.observability.tracing import create_job_search_graph_runner

runner = create_job_search_graph_runner(settings)
try:
    result = await runner.run(run_context)
finally:
    runner.close()
```

`RunContext` carries `user_id`, the pre-generated `search_run_id`, optional `schedule_id`,
`trigger_type`, bounds, and application services. Do not put credentials or provider clients in the
input state. The runner should be reused for multiple invocations in a long-lived worker and closed
when that process shuts down; a short-lived scheduled job should close it before exiting so queued
trace writes are flushed.

When tracing is enabled, `create_run_context(...)` assigns `search_run_id` as the root trace ID
before graph invocation. Graph nodes inherit the root metadata and tags. The database record stores
the same trace ID when the run reaches persistence, making a trace discoverable from either system.

## Database ownership boundary

Every user-owned repository method includes `user_id`; callers cannot fetch a profile, job, run,
schedule, or notification by an entity identifier alone. The transactional SQLAlchemy unit of work
now exposes concrete repositories for profile data and complete search history. Database foreign
keys repeat the ownership boundary so an inconsistent cross-user history cannot be committed.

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
make graph             compile the reusable graph and print its Mermaid topology
make db-upgrade        apply Alembic migrations
make run               run the foundation smoke entry point
make dispatch-due      claim and execute one finite due-schedule batch
```
