# Job Search Agent

Production-oriented foundation for a multi-user job intelligence and notification system. The
implementation follows `build_spec.md` phase by phase; this revision implements Phases 1 through 15.

## Quick start

Prerequisites: Python 3.13+, `uv`, Docker, and Docker Compose.

```bash
cp .env.example .env
make install
docker compose up -d --wait postgres
make db-upgrade
make dev
```

Leave `make dev` running. In another terminal, verify the process and database:

```bash
curl --fail http://localhost:8000/health/live
curl --fail http://localhost:8000/health/ready
```

OpenAPI documentation is available at `http://localhost:8000/docs`. The default `.env.example`
starts the API with Auth0, search providers, email, tracing, and metrics disabled. Authentication
fails closed when `AUTH_REQUIRED=false`, so protected `/me`, job, run, and schedule routes return
`401` until Auth0 is configured. A complete search workflow also requires:

- `OPENAI_API_KEY` plus model names supported by the configured OpenAI-compatible endpoint;
- at least one enabled search provider; Himalayas needs no key, while SerpApi, Jooble, and Adzuna do;
- Auth0 configuration from [Auth0 and management API](#auth0-and-management-api) when using the HTTP
  management surface.

Run `make check` to execute formatting, linting, type checking, and non-live tests. Stop the local
database with `docker compose down`; add `--volumes` only when you intentionally want to delete its
data. See [Local workflow configuration](#local-workflow-configuration) for providers and optional
integrations, and [Commands](#commands) for the complete command list.

## Capabilities by delivery phase

### Phase 1 capabilities

- Python 3.13 project managed by `uv` with a committed lock file.
- Central, validated Pydantic settings with no application-level `os.getenv` calls.
- Strongly typed, immutable domain models and provider/repository protocols.
- Async SQLAlchemy engine/session lifecycle and an explicit unit-of-work contract.
- Alembic configuration plus the first migration for the multi-user ownership boundary.
- Structured JSON logging with request/run context held in `ContextVar` values.
- Ruff, ty, and pytest quality gates exposed through `make check`.

### Phase 2 capabilities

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

### Phase 3 capabilities

- Provider-neutral `JobSearchProvider` protocol and a deterministic registry with enabled, priority,
  timeout, per-call result, fallback geography, and minimum-interval policies.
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

### Phase 4 capabilities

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

### Phase 5 capabilities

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

### Phase 6 capabilities

- One reusable compiled `StateGraph` for every user, schedule, and manual run; per-run identity and
  dependencies enter through typed LangGraph runtime context rather than global or mutable state.
- Small JSON-safe graph state containing profile/job/notification references, routing status,
  timestamps, and warnings; full domain objects remain in a run-scoped artifact workspace.
- Structured OpenAI title planning with the versioned `generate_queries_v2` prompt, deterministic
  title-only provider terms, explicit provider-side storage disablement, duplicate removal, and
  system/user query caps.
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

### Phase 7 capabilities

- A process-level `JobSearchGraphRunner` creates one `job_search_run` LangSmith root trace around
  the reusable graph while keeping tracing disabled by default.
- The pre-generated `search_run_id` is also the LangSmith root trace ID and is persisted in
  `search_runs.langsmith_trace_id`, so PostgreSQL history, runtime context, logs, notifications, and
  traces share one correlation value.
- Root metadata carries only IDs, versions, environment, graph/configuration versions, and trigger
  type; tags are deliberately low-cardinality and exclude names and email addresses.
- Privacy-safe child spans cover structured query generation, profile extraction, semantic scoring,
  per-job scoring tasks, provider searches, bounded website fetches, and notification delivery.
- OpenAI input, output, cached, and reasoning token counts are attached to LLM spans without
  retaining prompts, CV content, job descriptions, model narratives, or personal-site content.
- LangSmith exports only allowlisted, privacy-projected inputs and outputs by default. Unmarked
  LangGraph state is dropped at the client boundary, while non-live tests forcibly disable trace
  export. Website traces include the canonical URL without credentials, query parameters, or
  fragments and never include fetched page text.
- Provider spans include classified timeout, request, and response failures. Search text and
  bounded job summaries (title, company, location, source, and sanitized URL) can be enabled with
  `LANGSMITH_INCLUDE_SEARCH_CONTENT=true`; descriptions and raw provider payloads remain excluded.
- Profile-extraction failures expose a privacy-safe category, origin, exception class, model,
  retryability flag, and controlled detail in LangSmith. Raw provider messages and invalid model
  output remain excluded. Structured-output failures return `502`, transient provider failures
  return `503`, and unusable source content returns `422`.

### Phase 8 capabilities

- Multiple independent schedules per user are persisted with their original five-field cron
  expression and IANA timezone; `next_run_at` is calculated in UTC with DST-aware local-time rules.
- Owner-scoped create, list, read, update, enable/disable, and delete operations share a
  `ScheduleService` that also backs the authenticated Phase 9 API.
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

### Phase 9 capabilities

- A FastAPI management surface exposes `/me` profile, preference, schedule, manual-run, job-history,
  and run-history operations without accepting a client-supplied user ID.
- Auth0 API access tokens are verified for the configured RS256 algorithm, issuer, audience,
  expiration, not-before time, and signing key. A bounded JWKS cache refreshes when Auth0 rotates to
  an unknown key ID.
- Validated `(issuer, subject)` identities map to internal user UUIDs in the append-safe
  `user_identities` table. Email addresses are not identity keys, and raw JWTs never pass beyond the
  authentication dependency.
- Action permissions and human/service principal types are enforced independently from mandatory
  owner-scoped repository queries. Missing or invalid tokens return 401, missing permissions return
  403, and cross-user resource lookups return a non-enumerating 404.
- Invite-only Auth0 onboarding can create the local mapping on the first valid request or require an
  administrator to pre-provision it. Local deactivation immediately blocks management access and
  prevents future schedule claims.
- `/internal/dispatch` accepts only a machine-to-machine token with `runs:dispatch`; human tokens are
  denied. The Railway CLI worker remains the preferred path and still needs no Auth0 token.

### Phase 10 capabilities

- A locked, multi-stage `uv` Docker build installs the application non-editably, leaves build tools
  out of the runtime image, runs as a dedicated non-root user, and bakes in no credentials.
- Public `/health/live` and `/health/ready` probes distinguish process liveness from PostgreSQL and
  exact-Alembic-head readiness. Railway routes traffic only after the readiness probe succeeds.
- Every search run has hard LLM call, input-token, output-token, and estimated-cost ceilings. The
  existing query, provider-result, scoring-concurrency, scoring-volume, and notification-volume
  bounds remain the first cost-control layer.
- Content-free per-run LLM usage is persisted alongside search history: calls, failures, latency,
  input/output tokens, estimated micro-dollar cost, and budget breaches. Prompts and responses are
  never added to the usage record.
- A bearer-protected Prometheus endpoint aggregates runs, provider health, job funnel, LLM usage,
  estimated cost, and notification outcomes over a configurable lookback window.
- GitHub Actions runs formatting, linting, type checking, non-live tests, and a Docker build before a
  successful `main` revision can enter the approval-protected Railway deployment workflow.
- Railway Infrastructure as Code defines managed PostgreSQL, the API with a migration release step,
  and a finite dispatcher cron service. Secret values remain managed by Railway via `preserve()`.

### Phase 11 capabilities

- Each profile's search preferences can contain a validated `notification_email`; it is stored in a
  dedicated column and is deliberately separate from the Auth0 identity mapping.
- Selected jobs render as an escaped, ranked HTML digest with match scores, concise strengths and
  gaps, compensation/location metadata when available, and canonical job links. Full job
  descriptions are not sent.
- A Resend HTTP adapter enforces explicit timeouts, bounded response reads, safe typed failures, and
  bounded retries for transient transport, timeout, rate-limit, and server failures.
- Every digest intent is committed before the provider call. An atomic database claim and the stable
  Resend idempotency key `email-digest-v1:{user_id}:{search_run_id}` prevent duplicate delivery.
- Sent provider IDs and failed outcomes are persisted. Missing destinations and delivery failures
  are isolated as `partial_success` without losing the completed search results.
- API manual runs and Railway scheduled runs automatically receive the same email coordinator when
  `EMAIL_ENABLED=true`.

### Phase 12 capabilities

- SerpApi Google Jobs discovery is localized to Nigeria and bounded to one ten-result page per
  generated query, preserving the free-tier cost model.
- The free Himalayas JSON API adds Nigeria-eligible and worldwide remote roles with explicit
  country restrictions and source attribution.
- Search preferences explicitly model residence, preferred countries, work authorization, remote
  work countries, sponsorship needs, relocation willingness, and whether location is preferred or
  mandatory.
- Canonical jobs persist normalized remote-country restrictions and conservative sponsorship
  evidence; immutable observations retain the exact evidence seen on each run.
- Deterministic filters reject only definite geographic, relocation, authorization, or sponsorship
  incompatibilities before semantic scoring. Missing evidence remains unknown rather than being
  treated as rejection evidence.

### Phase 13 capabilities

- Each search run resolves SerpApi and Himalayas geography from the loaded user's explicit search
  preferences instead of applying one deployment-wide country to every user.
- SerpApi uses `preferred_countries` plus `preferred_locations`, falling back to
  `residence_country`; Himalayas uses `remote_work_countries`, falling back to
  `residence_country`.
- Multiple countries are distributed deterministically across the already-bounded generated query
  set, so geographic personalization does not multiply SerpApi calls or bypass per-run cost limits.
- `SERPAPI_COUNTRY`, `SERPAPI_LOCATION`, and `HIMALAYAS_COUNTRY` remain deployment fallbacks for
  profiles that do not contain geographic preferences.

### Phase 14 capabilities

- A Jooble regional API adapter adds Nigeria-first local-job coverage with validated response
  schemas, bounded streamed responses, typed failures, and privacy-safe LangSmith traces.
- Jooble searches use only the generated target title plus the user's resolved local location and
  are limited to one bounded result page with no automatic retry.
- Regional keys are protected from accidental cross-market use: a Nigeria-configured adapter skips
  requests targeted at another country rather than spending a Jooble credit on the wrong endpoint.
- Incomplete individual listings are skipped while malformed whole responses remain visible as a
  provider failure. Stable Jooble IDs and source attribution survive normalization and persistence.

### Phase 15 capabilities

- Authenticated users can retrieve their effective current search preferences through
  `GET /me/preferences` without re-running profile ingestion.
- `PUT /me/preferences` retains full-document replacement semantics, including resetting omitted
  fields to their validated defaults.
- `PATCH /me/preferences` merges only explicitly supplied fields, supports clearing lists with
  `[]` and nullable fields with `null`, and rejects empty or invalid partial updates.
- Preference reads and writes remain owner-scoped and independently require `profile:read` and
  `profile:write` respectively.

## Local workflow configuration

The quick start runs the development API with reload. `make api` runs the non-reloading listener
used by the container. Configure the integrations below before exercising the complete profile,
search, scoring, and notification workflow.

The local `.env.example` uses the OpenAI SDK against the OpenAI-compatible
`https://api.hcnsec.cn/v1` endpoint. Set `OPENAI_API_KEY` to a key issued by that provider;
`QUERY_MODEL`, `SCORING_MODEL`, `SUMMARIZATION_MODEL`, and `PROFILE_EXTRACTION_MODEL` are all
configured as `auto`. The selected upstream must support the Responses API and Structured Outputs.
The adapters disable provider-side response storage for these requests. Override `OPENAI_BASE_URL`
and the logical model variables to use a different compatible provider.

For Nigerian local jobs, create a SerpApi account and enable its Google Jobs adapter. The country
and location below are fallbacks for users who have not configured geography:

```dotenv
SERPAPI_ENABLED=true
SERPAPI_API_KEY=your-serpapi-key
SERPAPI_COUNTRY=NG
SERPAPI_LOCATION=Nigeria
SERPAPI_LANGUAGE=en
SERPAPI_MAX_RESULTS=10
SERPAPI_TIMEOUT_SECONDS=60
```

SerpApi currently includes 250 searches/month on its free plan. One eight-query weekly schedule
uses approximately 35 searches/month, so the free plan supports roughly seven users at that query
frequency. Each successful API call consumes one search regardless of the number of returned jobs;
the adapter intentionally fetches only the first ten-result Google Jobs page. The dedicated
60-second timeout allows Google Jobs searches to finish without raising the timeout for faster
providers. Incomplete individual listings are skipped rather than rejecting a response that also
contains usable jobs.

Jooble can supplement SerpApi for Nigeria-local roles. Request a key from the Nigeria Jooble API
page, then add the following variables locally or to the Railway API service:

```dotenv
JOOBLE_ENABLED=true
JOOBLE_API_KEY=your-nigeria-jooble-key
JOOBLE_BASE_URL=https://ng.jooble.org
JOOBLE_COUNTRY=NG
JOOBLE_LOCATION=Nigeria
JOOBLE_MAX_RESULTS=20
JOOBLE_TIMEOUT_SECONDS=30
```

Jooble documents 500 lifetime requests for a free API key. With the default eight generated
queries, one weekly run can use up to eight requests, or about 35 requests per month. The adapter
therefore requests one page, performs no automatic retry, stays disabled by default, and does not
call the Nigeria endpoint for a user query targeted at a different country. Jooble API keys are
regional: keep `JOOBLE_BASE_URL`, `JOOBLE_COUNTRY`, and the issued key aligned. Provider-run history
in PostgreSQL records each attempted Jooble invocation so usage can be monitored before adding more
scheduled users.

For remote roles, Himalayas exposes a free public API with structured country restrictions and no
API key. Enable it with the following fallback country:

```dotenv
HIMALAYAS_ENABLED=true
HIMALAYAS_COUNTRY=NG
HIMALAYAS_MAX_RESULTS=20
```

The country filter includes roles that permit workers in Nigeria and worldwide roles. The feed is
cached for 24 hours and rate limited, so it should not be polled more than daily. Job links and email
digests retain visible Himalayas attribution.

Adzuna remains available as an additional supported-market provider. Register for Adzuna API
credentials and set:

```dotenv
ADZUNA_ENABLED=true
ADZUNA_APP_ID=your-app-id
ADZUNA_APP_KEY=your-app-key
ADZUNA_COUNTRY=GB
```

Provider result limits, priority, request timeout, and minimum call interval are configured through
the remaining search variables in `.env.example`. Provider calls are failure-isolated and results
are deduplicated across sources. Do not enable multiple paid Google Jobs aggregators until their
incremental recall justifies the duplicate traffic.

Configure geographic eligibility explicitly through `PUT /me/preferences`. For a Nigerian user
who wants Nigeria-local roles and remote roles that can be performed from Nigeria:

```json
{
  "desired_titles": ["Platform Engineer"],
  "preferred_locations": ["Lagos", "Remote"],
  "residence_country": "NG",
  "preferred_countries": ["NG"],
  "work_authorization_countries": ["NG"],
  "remote_work_countries": ["NG"],
  "requires_visa_sponsorship": false,
  "willing_to_relocate": false,
  "location_policy": "prefer",
  "minimum_match_score": 75,
  "notification_email": "you@example.com"
}
```

Preference management has distinct read, replace, and partial-update operations:

```bash
# Read the complete effective document (requires profile:read).
curl --fail-with-body --silent --show-error \
  --header "Authorization: Bearer ${ACCESS_TOKEN}" \
  "${API_BASE_URL}/me/preferences" | jq

# Merge only desired_titles; all omitted fields are preserved (requires profile:write).
curl --fail-with-body --silent --show-error \
  --request PATCH "${API_BASE_URL}/me/preferences" \
  --header "Authorization: Bearer ${ACCESS_TOKEN}" \
  --header 'Content-Type: application/json' \
  --data '{"desired_titles":["Platform Engineer","Backend Engineer"]}' | jq
```

Use an empty list to clear a list preference, such as `{"desired_titles":[]}`. Nullable fields
(`residence_country`, `minimum_salary`, `salary_currency`, and `notification_email`) can be cleared
with `null`. `PUT /me/preferences` still replaces the complete document and should be used only
when the caller intends omitted fields to return to their defaults.

Use `location_policy="require"` only when jobs outside `preferred_countries` must be rejected.
Definite incompatibilities—such as a remote listing restricted to countries that exclude Nigeria,
or explicit no-sponsorship language when sponsorship is required—are rejected before LLM scoring.
Unknown eligibility remains eligible for semantic scoring instead of being guessed.

At run time, SerpApi targets `preferred_countries` and non-generic `preferred_locations`, while
Himalayas targets `remote_work_countries`. Both fall back to `residence_country`, then to their
environment defaults. When several countries are supplied, the user's ordering is preserved and
targets are distributed across generated queries. If `preferred_locations` and
`preferred_countries` have the same length, entries are treated as positionally paired; for example,
`["Lagos, Nigeria", "London, United Kingdom"]` pairs with `["NG", "GB"]`.

For semantic job scoring, the component weights in `.env.example` must total 100.
`MAX_SCORING_CONCURRENCY`, `MAX_JOBS_TO_SCORE_PER_RUN`, and `MAX_SELECTED_JOBS_PER_RUN` bound model
traffic and downstream notification volume.

## Job digest email with Resend

Verify a sending domain in Resend and create a sending-access API key. For local testing you may use
Resend's permitted test sender; for real recipients, use an address on your verified domain. Then
configure both the API and dispatcher processes:

```dotenv
EMAIL_ENABLED=true
EMAIL_PROVIDER=resend
RESEND_API_KEY=re_...
EMAIL_FROM=Job Notifier <jobs@notify.your-domain.example>
RESEND_BASE_URL=https://api.resend.com
RESEND_TIMEOUT_SECONDS=10
RESEND_MAX_RESPONSE_BYTES=1000000
RESEND_RETRY_ATTEMPTS=3
RESEND_RETRY_BACKOFF_SECONDS=0.5
```

Set the recipient through the authenticated preferences endpoint. This endpoint replaces the full
preferences document, so include the user's existing search fields as well as the destination:

```bash
curl --request PUT https://YOUR_API_DOMAIN/me/preferences \
  --header "Authorization: Bearer $ACCESS_TOKEN" \
  --header "Content-Type: application/json" \
  --data '{
    "desired_titles": ["Platform Engineer"],
    "preferred_locations": ["Remote"],
    "minimum_match_score": 75,
    "notification_email": "you@example.com"
  }'
```

`notification_email` is optional so a user can disable delivery by setting it to `null`. A run with
selected jobs but no destination completes as `partial_success`; no provider request is made. The
sender belongs in `EMAIL_FROM`, while each recipient belongs in that user's preferences—do not use
an Auth0 email claim as the delivery destination.

LangSmith tracing is optional. Create a LangSmith API key, then enable it with:

```dotenv
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your-langsmith-api-key
LANGSMITH_PROJECT=job-notifier-dev
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_HIDE_INPUTS=false
LANGSMITH_HIDE_OUTPUTS=false
LANGSMITH_INCLUDE_SEARCH_CONTENT=false
# Only required when the API key can access more than one workspace:
LANGSMITH_WORKSPACE_ID=
```

Use `LANGSMITH_HIDE_INPUTS=false` and `LANGSMITH_HIDE_OUTPUTS=false` to retain the codebase's
allowlisted safe projections. This shows bounded diagnostics such as a sanitized website URL,
HTTP status, parser version, character counts, source IDs, and controlled failure reasons. Raw CV
text, fetched page text, LLM prompts/responses, website credentials, query parameters, fragments,
and unmarked LangGraph state are still removed. Set either flag to `true` only when that entire
payload direction must be empty; doing so also hides the safe projections and makes traces less
useful for diagnosis.

Set `LANGSMITH_INCLUDE_SEARCH_CONTENT=true` to include generated search text and bounded job
summaries in each provider span. This applies to every traced user in that service, so enable it
only when the LangSmith project has appropriate access controls. Full descriptions, raw provider
payloads, URL query parameters, and fragments are still excluded.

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

## Auth0 and management API

Create an Auth0 API/resource server using a stable identifier such as
`https://api.job-notifier.example` and RS256 signing. Add these permissions:

```text
profile:read
profile:write
schedules:read
schedules:write
jobs:read
runs:read
runs:create
users:admin
runs:dispatch
```

For the human-facing application, use an Auth0 SPA with Authorization Code + PKCE, or a Regular Web
Application when FastAPI will act as a confidential BFF. Configure exact localhost callback, logout,
and web-origin URLs in Auth0; the API identifier is the access-token audience and need not be a
browsable URL.

Configure the API process:

```dotenv
AUTH_REQUIRED=true
AUTH_PROVIDER=auth0
AUTH0_ISSUER=https://YOUR_TENANT_REGION.auth0.com/
AUTH0_AUDIENCE=https://api.job-notifier.example
AUTH0_JWKS_URL=https://YOUR_TENANT_REGION.auth0.com/.well-known/jwks.json
AUTH0_ALGORITHM=RS256
AUTH_AUTO_PROVISION_USERS=true
```

For an initial private deployment, disable public signups in Auth0 and create approved users there.
With `AUTH_AUTO_PROVISION_USERS=true`, only those Auth0-approved identities are mapped locally on
their first valid API call. Set it to `false` after pre-provisioning identities when every local
mapping must be explicitly approved. Production configuration rejects `AUTH_REQUIRED=false`.

### Terminal onboarding against the deployed API

For terminal-only administration, create an Auth0 **Native** application, enable its **Device Code**
grant, enable the database connection used by the approved user, and authorize the application for
the Job Notifier API. On that API, enable RBAC and **Add Permissions in the Access Token**. Assign the
user a role containing only these ordinary user permissions:

```text
profile:read profile:write schedules:read schedules:write jobs:read runs:read runs:create
```

Create the approved database user under **User Management > Users**. Do not give this role
`users:admin` or `runs:dispatch`. Then obtain a human access token through the Device Authorization
Flow. These commands require `curl` and `jq`; `open` is the macOS command for opening the browser:

```bash
export API_BASE_URL='https://job-notifier-api-production.up.railway.app'
export AUTH0_DOMAIN='YOUR_TENANT_REGION.auth0.com'
export AUTH0_CLIENT_ID='YOUR_NATIVE_APPLICATION_CLIENT_ID'
export AUTH0_AUDIENCE='https://job-notifier-api-production.up.railway.app/'
export AUTH0_SCOPES='openid profile email profile:read profile:write schedules:read schedules:write jobs:read runs:read runs:create'

DEVICE_RESPONSE="$(curl --fail-with-body --silent --show-error \
  --request POST "https://${AUTH0_DOMAIN}/oauth/device/code" \
  --header 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "client_id=${AUTH0_CLIENT_ID}" \
  --data-urlencode "audience=${AUTH0_AUDIENCE}" \
  --data-urlencode "scope=${AUTH0_SCOPES}")"

export AUTH0_DEVICE_CODE="$(printf '%s' "$DEVICE_RESPONSE" | jq -r '.device_code')"
export AUTH0_DEVICE_INTERVAL="$(printf '%s' "$DEVICE_RESPONSE" | jq -r '.interval // 5')"
export AUTH0_VERIFICATION_URL="$(printf '%s' "$DEVICE_RESPONSE" | jq -r '.verification_uri_complete // .verification_uri')"
printf 'Complete Auth0 login at: %s\n' "$AUTH0_VERIFICATION_URL"
open "$AUTH0_VERIFICATION_URL"

auth0_device_token() {
  while true; do
    TOKEN_RESPONSE="$(curl --silent --show-error \
      --request POST "https://${AUTH0_DOMAIN}/oauth/token" \
      --header 'Content-Type: application/x-www-form-urlencoded' \
      --data-urlencode "client_id=${AUTH0_CLIENT_ID}" \
      --data-urlencode "device_code=${AUTH0_DEVICE_CODE}" \
      --data-urlencode 'grant_type=urn:ietf:params:oauth:grant-type:device_code')"
    if printf '%s' "$TOKEN_RESPONSE" | jq -e '.access_token' >/dev/null; then
      export ACCESS_TOKEN="$(printf '%s' "$TOKEN_RESPONSE" | jq -r '.access_token')"
      printf 'Access token acquired.\n'
      return 0
    fi
    TOKEN_ERROR="$(printf '%s' "$TOKEN_RESPONSE" | jq -r '.error // "unknown_error"')"
    if [ "$TOKEN_ERROR" = 'slow_down' ]; then
      AUTH0_DEVICE_INTERVAL=$((AUTH0_DEVICE_INTERVAL + 5))
    elif [ "$TOKEN_ERROR" != 'authorization_pending' ]; then
      printf 'Auth0 token request failed: %s\n' "$TOKEN_RESPONSE" >&2
      return 1
    fi
    sleep "$AUTH0_DEVICE_INTERVAL"
  done
}

auth0_device_token
unset -f auth0_device_token
```

The API has `AUTH_AUTO_PROVISION_USERS=true` in the Railway configuration, so the first authenticated
`/me` request creates the internal user mapping. Ingest the public website, replace the example
preferences and recipient, then start the same workflow used by scheduled runs:

```bash
curl --fail-with-body --silent --show-error \
  --header "Authorization: Bearer ${ACCESS_TOKEN}" \
  "${API_BASE_URL}/me" | jq

WEBSITE_RESPONSE="$(curl --fail-with-body --silent --show-error \
  --request POST "${API_BASE_URL}/me/websites" \
  --header "Authorization: Bearer ${ACCESS_TOKEN}" \
  --header 'Content-Type: application/json' \
  --data '{"website_urls":["https://uthmanallison.com/"]}')"
printf '%s' "$WEBSITE_RESPONSE" | jq
export PROFILE_ID="$(printf '%s' "$WEBSITE_RESPONSE" | jq -r '.profile.profile_id')"

curl --fail-with-body --silent --show-error \
  --request PUT "${API_BASE_URL}/me/preferences" \
  --header "Authorization: Bearer ${ACCESS_TOKEN}" \
  --header 'Content-Type: application/json' \
  --data '{
    "desired_titles": ["Platform Engineer", "Backend Engineer"],
    "desired_seniority": ["senior"],
    "preferred_locations": ["Lagos, Nigeria", "Remote"],
    "residence_country": "NG",
    "preferred_countries": ["NG"],
    "work_authorization_countries": ["NG"],
    "remote_work_countries": ["NG"],
    "requires_visa_sponsorship": false,
    "willing_to_relocate": false,
    "location_policy": "prefer",
    "remote_preferences": ["remote", "hybrid"],
    "preferred_skills": ["Python", "FastAPI", "PostgreSQL"],
    "employment_types": ["full_time"],
    "max_job_age_days": 7,
    "minimum_match_score": 75,
    "max_queries_per_run": 8,
    "max_jobs_to_score_per_run": 30,
    "notification_email": "YOUR_EMAIL_ADDRESS"
  }' | jq

curl --fail-with-body --silent --show-error \
  --header "Authorization: Bearer ${ACCESS_TOKEN}" \
  "${API_BASE_URL}/me/profile" | jq

RUN_RESPONSE="$(curl --fail-with-body --silent --show-error --max-time 1300 \
  --request POST "${API_BASE_URL}/me/search" \
  --header "Authorization: Bearer ${ACCESS_TOKEN}" \
  --header 'Content-Type: application/json' \
  --data '{}')"
printf '%s' "$RUN_RESPONSE" | jq
export SEARCH_RUN_ID="$(printf '%s' "$RUN_RESPONSE" | jq -r '.search_run_id')"

curl --fail-with-body --silent --show-error \
  --header "Authorization: Bearer ${ACCESS_TOKEN}" \
  "${API_BASE_URL}/me/runs/${SEARCH_RUN_ID}" | jq

curl --fail-with-body --silent --show-error \
  --header "Authorization: Bearer ${ACCESS_TOKEN}" \
  "${API_BASE_URL}/me/jobs?days=30&limit=100" | jq
```

If the LLM returns content that cannot be parsed into the profile schema, the API returns an
actionable response without returning the raw model output:

```json
{
  "detail": "LLM response did not match the required website profile schema",
  "error_code": "structured_output_invalid",
  "error_origin": "llm_response_parsing",
  "retryable": false
}
```

The website must be publicly reachable; localhost, private network addresses, and non-HTTP(S) URLs
are rejected by the ingestion boundary. `PUT /me/preferences` replaces the entire preferences
document, so send every preference that should remain active. These HTTPS commands can run from any
internet-connected terminal; they do not require `railway shell`, `railway ssh`, or
`railway run`. Use Railway CLI environment injection only for trusted internal CLI operations or
diagnostics, because those commands connect directly to production resources.

Apply migrations, then run the API:

```bash
make db-upgrade
make api
```

Clients request an access token for `AUTH0_AUDIENCE` and send it as
`Authorization: Bearer <access-token>`. An Auth0 ID token is not accepted. The OpenAPI document is at
`http://localhost:8000/docs`; all business-management routes still require a valid access token.

The optional `/internal/dispatch` route requires a distinct Auth0 Machine-to-Machine application
whose client-credentials grant contains only `runs:dispatch`. Do not grant that permission to the
human application. Railway cron should continue running the internal `job-notifier dispatch-due`
command directly (or `uv run job-notifier dispatch-due` from a source checkout).

## Schedule management and manual runs

The authenticated `/me/schedules` and `/me/search` routes are the normal management surface. Trusted
deployment tooling can still bootstrap schedules using internal UUIDs already stored in PostgreSQL:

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

`run-now` remains a trusted internal command. The public `/me/search` endpoint resolves `user_id`
from the validated authenticated principal and never accepts it from a request body.

To invoke the complete graph locally, first create a user, profile, and preferences through the API
or trusted bootstrap tooling, then run:

```bash
uv run job-notifier run-now \
  --user-id 00000000-0000-0000-0000-000000000001
```

This uses the same executor, usage meter, persistence, notification boundary, and finalization path
as a scheduled run.

## Production deployment on Railway

The repository contains current Railway Infrastructure as Code in `.railway/railway.ts`; legacy
`railway.json`/`railway.toml` Config as Code is deliberately not used. The desired project contains:

- managed PostgreSQL;
- `job-notifier-api`, built from `Dockerfile`, with `alembic upgrade head` as its pre-deploy command
  and `/health/ready` as its traffic health check;
- `job-notifier-dispatcher`, running `job-notifier dispatch-due` at `0 * * * 1` UTC and exiting after
  each finite batch.

GitHub autodeploy builds the connected revision but does not run `railway config apply`. After an
IaC change, review and apply the plan explicitly, or mirror the changed variables in the Railway
dashboard for every affected service.

The current Railway trigger runs at the start of every hour on Mondays in UTC. PostgreSQL remains
the source of truth, and only schedules whose timezone-aware `next_run_at` is due execute a graph.
Monday schedules are therefore delayed by no more than an hour, subject to the UTC boundary.

Initial setup:

1. Create an empty Railway project and a `production` environment. Install Railway CLI 5.42.1 or
   newer, authenticate, and link this checkout to that project/environment.
2. Run `npm ci --prefix .railway`, then review `railway config plan` and apply it with
   `railway config apply`. Review every plan; destructive changes require separate confirmation.
3. In both application services, set `OPENAI_API_KEY` to an OpenRouter key, plus
   `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `ADZUNA_COUNTRY`, `AUTH0_ISSUER`, `AUTH0_AUDIENCE`, and
   `AUTH0_JWKS_URL`. Railway configures `OPENAI_BASE_URL=https://openrouter.ai/api/v1` and the model
   roles declared in `.railway/railway.ts`; review that file before applying an IaC change. Set
   `RESEND_API_KEY` and `EMAIL_FROM`. Railway enables the Resend coordinator for both services, and
   deployment fails fast when either value is missing.
4. Set current model prices in `LLM_INPUT_COST_USD_PER_MILLION_TOKENS` and
   `LLM_OUTPUT_COST_USD_PER_MILLION_TOKENS` on both services. Zero keeps token/call ceilings active
   but makes the monetary estimate zero, so production should use the actual prices for its models.
   If roles use different models, use the highest applicable input and output rates so the guard is
   conservative.
5. On the API service, set a randomly generated `MONITORING_API_KEY`. Never reuse an Auth0 client
   secret, OpenAI key, or Railway token for monitoring.
6. Add a GitHub `production` environment, require reviewer approval, and add its project-scoped
   `RAILWAY_TOKEN` and `RAILWAY_ENVIRONMENT_ID` secrets. Protect `main` and require the `CI / quality`
   check. The deploy workflow checks out the exact tested SHA, applies only non-destructive IaC
   changes automatically, deploys the API, waits for its migration/readiness gate, then deploys the
   dispatcher.

The Docker image contains no `.env` file. Runtime credentials are injected only by Railway service
variables, are represented as `SecretStr` inside settings, and are excluded from structured logs.
Rotate a secret in Railway and redeploy the affected services; do not edit the IaC file with its
value. Back up PostgreSQL before migration changes and test every upgrade and downgrade path in a
non-production environment.

After deployment, verify:

```bash
curl --fail https://YOUR_API_DOMAIN/health/live
curl --fail https://YOUR_API_DOMAIN/health/ready
curl --fail \
  -H "Authorization: Bearer $MONITORING_API_KEY" \
  https://YOUR_API_DOMAIN/metrics
```

`/metrics` contains aggregate counts and ratios only; it includes no user IDs, email addresses,
profile text, job descriptions, prompts, or model responses. Use it with a Prometheus-compatible
scraper. Railway service CPU/memory/restart metrics, structured application logs, PostgreSQL run
history, and privacy-hardened LangSmith traces provide the remaining operational layers.

## Railway cron dispatcher

The Railway IaC dispatcher service uses this start command inside the production image:

```bash
job-notifier dispatch-due
```

Railway currently invokes the dispatcher at `0 * * * 1`, at the start of each UTC hour on Monday.
PostgreSQL remains the source of truth and the dispatcher selects rows whose timezone-derived
`next_run_at` is due. Each invocation handles at most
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

The minimum configuration depends on what is being run:

- health checks and OpenAPI: the copied `.env.example` plus local PostgreSQL;
- profile extraction and search: LLM credentials/models and at least one enabled provider;
- protected management routes: Auth0 issuer, audience, and JWKS settings;
- email delivery, tracing, and metrics: their respective feature flags and credentials.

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

To add a search provider, implement `JobSearchProvider`, translate its response only inside the
adapter, add a bounded configuration group with credentials/timeouts/result limits, register it in
`create_job_search_service`, and run the shared provider contract tests. Provider failures must map
to typed outcomes; no provider response model should cross into graph or persistence code.

## Notification provider extension

The production `EmailNotificationCoordinator` now renders and persists digests while
`ResendEmailProvider` owns Resend HTTP details. To add another channel, implement
`NotificationProvider.send(...)`, add a coordinator or rendering policy where channel-specific
content differs, and compose it centrally without changing the graph. Preserve persist-before-send,
the atomic delivery claim, stable idempotency keys, explicit network bounds, typed failure state,
and `observability.boundaries.send_notification` redaction. Add adapter contract, retry, timeout,
duplicate-delivery, and failure-isolation tests before enabling a provider.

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

The production context factory owns the query, search, and scoring clients for one invocation. The
executor composes the Phase 11 email coordinator when `EMAIL_ENABLED=true`; when selected jobs exist
without an enabled coordinator or per-user destination, the run finalizes as `partial_success`
instead of pretending delivery occurred. The graph boundary remains channel-neutral.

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
make dev               run the local API with reload
make api               run the production-style API listener
make graph             compile the reusable graph and print its Mermaid topology
make db-upgrade        apply Alembic migrations
make run               validate settings and emit a readiness log
make dispatch-due      claim and execute one finite due-schedule batch
make docker-build      build the production container locally
```
