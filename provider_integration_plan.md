# Job Provider Expansion Implementation Plan

**Status:** Proposed  
**Last updated:** 2026-08-31  
**Related specification:** `build_spec.md`, especially sections 18–20 and phases 12–13

## 1. Objective

Expand the job-search workflow beyond Adzuna, SerpApi, and Himalayas with the following sources:

1. Jooble Nigeria.
2. Jobicy.
3. Remotive.
4. Greenhouse public job boards.
5. Lever public job boards.
6. Ashby public job boards.
7. Ardent Africa.
8. Arbeitnow.

The implementation must preserve the existing provider abstraction, normalize every result through
`RawJob`, isolate provider failures, respect each source's usage rules, and avoid multiplying bulk
feed requests by the number of generated search queries.

## 2. Current Baseline

The repository already provides:

- `JobSearchProvider.search(JobSearchRequest) -> Sequence[RawJob]`.
- A deterministic provider registry with enablement, priority, timeout, result limit, country,
  location, and minimum request interval.
- Failure-isolated concurrent provider execution for each generated query.
- Per-user SerpApi and Himalayas geographic targeting.
- Provider-neutral normalization, deduplication, filtering, scoring, persistence, and notification.
- Privacy-safe provider traces and provider-run history in PostgreSQL.
- Contract tests shared by Adzuna, SerpApi, and Himalayas.

No job-table migration is expected for the new providers because the canonical model already stores
provider identity, external identity, location, remote eligibility, compensation, employment type,
description, and canonical URL.

## 3. Provider Classification

| Provider | Invocation model | Primary coverage | Authentication | Initial priority |
|---|---|---|---|---:|
| Jooble Nigeria | Server-side query | Nigerian local jobs | API key | 60 |
| Ardent Africa | Server-side query plus bounded detail hydration | African jobs | Optional API key | 70 |
| Greenhouse | Cached company feeds | Curated employers | Public GET | 80 |
| Lever | Cached company feeds | Curated employers | Public GET | 81 |
| Ashby | Cached company feeds | Curated employers | Public GET | 82 |
| Jobicy | Cached global feed | Worldwide remote jobs | None | 90 |
| Remotive | Cached global feed | Worldwide remote jobs | None | 100 |
| Arbeitnow | Cached regional feed | Europe and UK | None | 120 |

Priority controls deterministic registry order only. It must not be treated as a quality score or
as permission to bypass per-provider request limits.

## 4. Architectural Decisions

### 4.1 Keep the provider protocol

Every adapter continues to implement:

```python
class JobSearchProvider(Protocol):
    @property
    def name(self) -> str: ...

    async def search(self, request: JobSearchRequest) -> Sequence[RawJob]: ...
```

The graph and `JobSearchService` must not contain provider-specific response parsing.

### 4.2 Add a shared public-feed cache

Jobicy, Remotive, Greenhouse, Lever, Ashby, and Arbeitnow expose feeds rather than a global search
API suitable for repeated title queries. Add an application-lifetime, in-memory cache with:

- A cache key containing provider and public feed scope, never user identity.
- Configurable positive TTL.
- Async single-flight refresh so concurrent queries share one upstream request.
- Bounded response streaming before data enters the cache.
- No caching of timeouts, HTTP errors, invalid JSON, or invalid response models.
- Immutable cached snapshots.
- Explicit invalidation on process restart; PostgreSQL is not required for the first version.
- Cache-hit, cache-miss, refresh-duration, refresh-failure, and snapshot-size metrics.

Suggested interface:

```python
class PublicFeedCache(Protocol):
    async def get_or_load(
        self,
        *,
        key: str,
        ttl_seconds: float,
        loader: Callable[[], Awaitable[tuple[RawJob, ...]]],
    ) -> tuple[RawJob, ...]: ...
```

Do not set `ProviderRegistration.minimum_interval_seconds` to the complete feed TTL. The service
rate gate runs for every logical query and would otherwise pause each query for hours. The cache
owns upstream feed refresh frequency; the registry interval remains a small protection around
logical calls.

### 4.3 Filter cached feeds locally

After loading a cached feed, select jobs using deterministic title matching:

1. Normalize Unicode, HTML entities, punctuation, and whitespace.
2. Prefer an exact normalized target-title phrase in the job title.
3. Otherwise require all significant target-title tokens in the job title.
4. Do not use profile text or an LLM in a provider adapter.
5. Apply geographic eligibility conservatively; unknown eligibility remains unknown.
6. Preserve provider publication order, then apply `request.max_results`.

This first-stage matching is retrieval, not final relevance filtering. Existing hard filters and LLM
scoring remain authoritative downstream.

### 4.4 Preserve source attribution

Every adapter must:

- Use a stable lowercase provider name.
- Preserve the provider's canonical job URL.
- Include required attribution in `RawJob.payload`.
- Use stable external IDs where the source supplies them.
- Prefix IDs with board or market identifiers when the upstream ID is not globally unique.
- Never present a provider's listing as an original Job Notifier posting.

### 4.5 Apply geography from explicit preferences

Extend `resolve_provider_targets` as follows:

- Jooble uses `preferred_countries` and matching `preferred_locations`, falling back to
  `residence_country`, then `JOOBLE_COUNTRY`.
- Ardent uses explicit preferred locations and countries, falling back to residence.
- Jobicy and Remotive treat geography as remote-work eligibility, derived from
  `remote_work_countries` and residence country.
- Arbeitnow uses preferred country only when it matches a configured market.
- ATS feeds retain the job's own location and eligibility; they do not invent a user-specific
  search location.

CV or website locations must not become provider geography without explicit preferences.

## 5. Shared Foundation Work

### 5.1 New modules

```text
src/job_notifier/search/
├── feed_cache.py
├── feed_matching.py
├── company_boards.py
└── providers/
    ├── jooble.py
    ├── jobicy.py
    ├── remotive.py
    ├── greenhouse.py
    ├── lever.py
    ├── ashby.py
    ├── ardent.py
    └── arbeitnow.py
```

### 5.2 Shared HTTP behavior

Extract or reuse one internal response reader that provides:

- Explicit connect/read timeout.
- Streaming byte limit.
- JSON content validation.
- Controlled `ProviderTimeoutError`, `ProviderRequestError`, and `ProviderResponseError`.
- No upstream response bodies, credentials, or URLs containing secrets in errors.
- `Retry-After` support where a provider returns HTTP 429.

Do not introduce automatic retries for every provider call initially. Retry only idempotent GETs,
and only where the provider terms and rate limits allow it. Jooble uses POST for search and should
not be retried without a provider-specific decision.

### 5.3 Company-board configuration

Add a committed TOML file containing public company board identifiers:

```toml
[[boards]]
provider = "greenhouse"
company = "Example Company"
token = "example"
enabled = true

[[boards]]
provider = "lever"
company = "Example Company"
token = "example"
region = "global"
enabled = true

[[boards]]
provider = "ashby"
company = "Example Company"
token = "ExampleCompany"
enabled = true
```

Configuration requirements:

- Validate with Pydantic before the application starts.
- Reject duplicate `(provider, token)` entries.
- Bound the number of configured boards.
- Bound concurrent board refreshes.
- Treat tokens as public routing identifiers, not credentials.
- Allow `COMPANY_BOARDS_FILE` to select a different deployment file.

## 6. Provider-Specific Plans

### 6.1 Jooble Nigeria

Source: [Jooble Nigeria API registration](https://ng.jooble.org/api/about) and
[Jooble REST API documentation](https://help.jooble.org/en/support/solutions/articles/60001448238).

Implementation:

- Provider name: `jooble`.
- Endpoint: configurable Nigerian Jooble base URL plus `/api/{api_key}`.
- Method: `POST` with `application/json`.
- Keywords: `request.query.target_title` only.
- Location: explicit query location, resolved provider location, or country display name.
- Start with one page and a bounded `ResultOnPage`.
- Map Jooble `id`, `title`, `company`, `location`, `snippet`, `salary`, `type`, `link`, and
  `updated` into `RawJob`.
- Parse salary only when amount and currency can be determined without guessing.
- Treat the Jooble ID as stable and keep Jooble/source attribution in payload.
- Validate that the configured endpoint matches the configured country.

Cost controls:

- The documented free allowance is 500 lifetime requests per key as of this plan date.
- Emit a request counter metric and a warning at configurable thresholds.
- Default to one page and no retry.
- Keep disabled by default.
- Require an explicit production decision before adding users that would exhaust the free key.

Configuration:

```dotenv
JOOBLE_ENABLED=false
JOOBLE_API_KEY=
JOOBLE_BASE_URL=https://ng.jooble.org
JOOBLE_COUNTRY=NG
JOOBLE_PRIORITY=60
JOOBLE_MAX_RESULTS=20
JOOBLE_MAX_RESPONSE_BYTES=5000000
JOOBLE_MINIMUM_INTERVAL_SECONDS=1
JOOBLE_TIMEOUT_SECONDS=30
```

Acceptance:

- A Nigerian title/location request produces valid `RawJob` objects.
- The API key is absent from traces, logs, exception messages, and persisted URLs.
- Empty results are a successful provider outcome.
- HTTP 403 is classified as a provider request/configuration failure without exposing the key.

### 6.2 Jobicy

Source: [Jobicy public remote-jobs API](https://github.com/Jobicy/remote-jobs-api).

Implementation:

- Provider name: `jobicy`.
- Fetch the bulk remote-jobs endpoint once per cache TTL, without a per-query `tag` request.
- Load up to the documented maximum and filter titles locally.
- Map ID, title, company, geography, industry, type, description, URL, publication date, and
  annual salary fields.
- Map `Anywhere` to worldwide remote eligibility.
- Map known geographic slugs conservatively; unknown text remains eligibility `unknown`.
- Set work arrangement to remote.
- Preserve Jobicy attribution and canonical URL.

Configuration:

```dotenv
JOBICY_ENABLED=false
JOBICY_BASE_URL=https://jobicy.com
JOBICY_PRIORITY=90
JOBICY_MAX_RESULTS=50
JOBICY_FEED_LIMIT=200
JOBICY_FEED_TTL_SECONDS=3600
JOBICY_MAX_RESPONSE_BYTES=10000000
JOBICY_TIMEOUT_SECONDS=30
```

Acceptance:

- Eight generated queries in one application process cause at most one upstream refresh within
  the TTL.
- Concurrent runs use single-flight refresh rather than duplicating the request.
- Worldwide jobs remain eligible for a Nigerian user.
- Country-restricted jobs retain structured eligibility evidence.

### 6.3 Remotive

Source: [Remotive public API documentation](https://github.com/remotive-io/remote-jobs-api).

Implementation:

- Provider name: `remotive`.
- Fetch `/api/remote-jobs` as one cached feed and filter locally.
- Default TTL to six hours to follow the recommendation of no more than four fetches daily.
- Map ID, URL, title, company, candidate location, category, type, publication date, salary, and
  description.
- Parse candidate-location restrictions conservatively.
- Set work arrangement to remote.
- Preserve the Remotive URL and visible source attribution required by its terms.
- Document that public listings may be delayed by approximately 24 hours.

Configuration:

```dotenv
REMOTIVE_ENABLED=false
REMOTIVE_BASE_URL=https://remotive.com
REMOTIVE_PRIORITY=100
REMOTIVE_MAX_RESULTS=50
REMOTIVE_FEED_TTL_SECONDS=21600
REMOTIVE_MAX_RESPONSE_BYTES=15000000
REMOTIVE_TIMEOUT_SECONDS=30
```

Acceptance:

- No more than one upstream refresh occurs in a six-hour window.
- Email and API job links point to Remotive where required.
- Attribution cannot be disabled through user preferences.
- Location text that cannot be confidently mapped does not cause a hard rejection.

### 6.4 Greenhouse

Source: [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html).

Implementation:

- Provider name: `greenhouse`.
- For each configured board token, request the public jobs endpoint with `content=true`.
- Do not use application-submission endpoints.
- Cache each company board separately.
- Use `{board_token}:{job_id}` as the stable external ID.
- Get company name from validated board configuration.
- Map title, location, offices, departments, updated timestamp, content, and absolute URL.
- Keep board metadata in payload without retaining arbitrary API response data.

Acceptance:

- Public GET endpoints require no secret.
- One failing board does not discard successful boards.
- Duplicate upstream job IDs on different boards remain distinct.
- HTML descriptions are normalized through the existing normalizer.

### 6.5 Lever

Source: [Lever Postings API](https://github.com/lever/postings-api).

Implementation:

- Provider name: `lever`.
- Support global and EU posting hosts from board configuration.
- Request published postings as JSON and cache each company site separately.
- Use `{region}:{site_token}:{posting_id}` as the stable external ID.
- Get company name from validated board configuration.
- Map text, categories, workplace/location, commitment, description, hosted URL, and timestamps.
- Do not submit applications through this integration.

Acceptance:

- EU boards never fall back silently to the global host.
- Hosted/canonical URLs remain intact after normalization.
- Missing optional categories or salary fields do not invalidate otherwise usable jobs.

### 6.6 Ashby

Source: [Ashby public Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api).

Implementation:

- Provider name: `ashby`.
- Request each configured public board with `includeCompensation=true`.
- Cache each board separately.
- Use `{board_token}:{job_id_or_stable_url_key}` as the external ID.
- Get company name from validated board configuration.
- Map title, primary and secondary locations, department, team, employment type, remote flag,
  description, publication date, job URL, apply URL, and compensation.
- Include only public/listed jobs returned by the public posting endpoint.

Acceptance:

- Compensation is retained only when currency and period are valid.
- Secondary locations are retained as bounded payload metadata.
- Unlisted or malformed postings do not enter the canonical job set.

### 6.7 Ardent Africa

Source: [Ardent Africa public jobs API](https://docs.ardent.africa/docs/developers/endpoints).

Implementation:

- Provider name: `ardent`.
- Query `/public/v1/jobs` using target title, explicit location, and bounded pagination.
- Use the optional API key only when configured; never require it for the public tier.
- Because the list response may not contain the employer, hydrate a bounded number of detail
  endpoints with capped concurrency before constructing `RawJob`.
- Map ID/slug, title, employer, description, location, workplace type, employment type, seniority,
  skills, publication date, deadline, and visible compensation.
- Convert minor-unit compensation using the accompanying currency; do not assume every amount is
  Ghanaian pesewas.
- Validate the canonical website job URL against the live API/documentation before coding it.

Configuration:

```dotenv
ARDENT_ENABLED=false
ARDENT_API_KEY=
ARDENT_BASE_URL=https://api.ardent.africa
ARDENT_PRIORITY=70
ARDENT_MAX_RESULTS=20
ARDENT_DETAIL_CONCURRENCY=4
ARDENT_MAX_RESPONSE_BYTES=5000000
ARDENT_MINIMUM_INTERVAL_SECONDS=1
ARDENT_TIMEOUT_SECONDS=30
```

Acceptance:

- Missing hidden salary bounds remain `None`.
- A failed detail request is isolated to that listing.
- Provider success with zero matched jobs remains a successful outcome.
- Initial production rollout is labelled experimental until listing volume is measured.

### 6.8 Arbeitnow

Source: [Arbeitnow free Job Board API](https://www.arbeitnow.com/blog/job-board-api).

Implementation:

- Provider name: `arbeitnow`.
- Support Germany/Europe and UK feeds as explicit configured markets.
- Fetch bounded pages once per cache TTL and filter titles locally.
- Prefix external IDs with market.
- Map slug/ID, title, company, location, remote flag, tags, description, URL, and creation date.
- Map explicit visa-sponsorship evidence when supplied by the API.
- Do not infer UK/European work authorization from a remote flag alone.

Configuration:

```dotenv
ARBEITNOW_ENABLED=false
ARBEITNOW_MARKETS=DE,UK
ARBEITNOW_PRIORITY=120
ARBEITNOW_MAX_RESULTS=50
ARBEITNOW_MAX_PAGES=2
ARBEITNOW_FEED_TTL_SECONDS=21600
ARBEITNOW_MAX_RESPONSE_BYTES=10000000
ARBEITNOW_TIMEOUT_SECONDS=30
```

Acceptance:

- Market-specific IDs and URLs do not collide.
- Visa-sponsorship values are based only on explicit provider evidence.
- The adapter makes no upstream request for a configured market outside its refresh window.

## 7. Configuration and Composition Changes

Update:

- `SearchSettings` with provider-specific typed settings and validators.
- `.env.example` with every variable, disabled by default.
- `create_job_search_service` to validate credentials and register enabled providers.
- `README.md` with setup, source terms, quotas, and Railway variables.
- `search/targeting.py` with Jooble and Ardent per-user targeting.
- `tests/unit/test_config.py` and `tests/unit/test_provider_registry.py`.

Application startup must fail when an enabled provider is missing a required secret or has invalid
configuration. Disabled providers must not require credentials.

## 8. Observability

Every provider must use the existing `trace_boundary` pattern:

```text
provider.jooble
provider.jobicy
provider.remotive
provider.greenhouse
provider.lever
provider.ashby
provider.ardent
provider.arbeitnow
```

Safe trace content:

- Provider name.
- Query ID and optionally query text under the existing explicit search-content flag.
- Country/location targeting.
- Result count and bounded safe job summaries.
- Cache hit/miss and snapshot age for feed sources.
- Stable error code, HTTP status category, retryability, and duration.

Never trace:

- Jooble or Ardent API keys.
- Full upstream response bodies.
- Unbounded job descriptions.
- User profile/CV content.
- Arbitrary provider error pages.

Add aggregate metrics for requests, failures, timeouts, jobs returned, jobs normalized, duplicate
rate, cache hit rate, feed age, and estimated quota consumption.

## 9. Testing Plan

### 9.1 Unit tests per provider

Test:

- Correct endpoint, method, headers, and query/body parameters.
- Pydantic response validation.
- Complete and sparse response mapping.
- Stable external identity.
- Employment, compensation, date, location, remote, and eligibility mapping.
- Empty successful responses.
- Result bounds.
- Timeout, transport, HTTP status, oversized body, invalid content length, invalid JSON, and
  invalid schema classification.
- Secret and response-body redaction.

Use `httpx.MockTransport`; do not call live provider APIs in the default test suite.

### 9.2 Shared contract tests

Extend `tests/contracts/test_job_search_provider_contract.py` so every concrete provider proves:

- Stable lowercase name.
- Provider-neutral `RawJob` output.
- Bounded results.
- Stable external identity.
- Correct use of `target_title` rather than the full generated terms.
- Controlled failure types.
- Privacy-safe traces.

### 9.3 Feed-cache tests

Test:

- Cache hit and expiry.
- Single-flight concurrent refresh.
- Failed refresh not cached.
- Scope isolation between provider/board/market keys.
- No user-specific values in cache keys.
- Deterministic local title filtering.

### 9.4 Workflow tests

Test:

- One failed new provider plus one successful provider produces partial success.
- Duplicate jobs across Jooble, SerpApi, ATS boards, and remote feeds collapse correctly.
- Nigerian and worldwide-remote eligibility survives normalization and filtering.
- Eight graph queries cause one refresh per cached feed.
- Selected jobs retain provider attribution in persisted history and email.

### 9.5 Optional live tests

Add opt-in tests marked `live` for sources that require no key. They must be excluded from
`make check`, bounded to one request, and validate only response shape rather than listing content.

## 10. Delivery Phases

### Phase A — Shared feed infrastructure

- [ ] Implement `PublicFeedCache` with single-flight refresh.
- [ ] Implement deterministic feed title matching.
- [ ] Add shared bounded HTTP response utilities where useful.
- [ ] Add cache metrics, safe tracing, and unit tests.
- [ ] Add validated company-board configuration loader.

### Phase B — Nigeria-first query coverage

- [x] Implement Jooble Nigeria.
- [x] Extend per-user Jooble targeting.
- [ ] Add quota documentation and metrics.
- [ ] Run in shadow mode and compare recall/duplicates with SerpApi.

### Phase C — Remote feeds

- [ ] Implement Jobicy.
- [ ] Implement Remotive.
- [ ] Verify attribution in API output and email.
- [ ] Validate worldwide/restricted eligibility against Nigerian profiles.

### Phase D — Direct company boards

- [ ] Implement Greenhouse.
- [ ] Implement Lever global and EU hosts.
- [ ] Implement Ashby.
- [ ] Seed a small reviewed board list.
- [ ] Add per-board isolation, cache, concurrency bounds, and metrics.

### Phase E — Africa and Europe expansion

- [ ] Implement Ardent Africa behind an experimental flag.
- [ ] Implement Arbeitnow markets.
- [ ] Measure unique jobs and selected jobs before keeping either enabled.

### Phase F — Documentation and production rollout

- [ ] Update `build_spec.md` with a new provider-expansion phase.
- [ ] Update README and `.env.example`.
- [ ] Add Railway variables one provider at a time.
- [ ] Run the full formatting, linting, type-checking, and test suite.
- [ ] Enable providers sequentially with an observation window between each.

## 11. Rollout Strategy

For each provider:

1. Deploy code with the provider disabled.
2. Add credentials/configuration and enable in a staging or manual run.
3. Inspect LangSmith provider traces and `search_provider_runs`.
4. Compare raw, normalized, duplicate, filtered, scored, selected, and notified counts.
5. Confirm source attribution and canonical links.
6. Run for at least two scheduled cycles before enabling the next provider.
7. Disable any provider whose incremental selected-job yield does not justify its cost or noise.

Suggested retention criteria after the observation window:

- Provider request success rate at least 95%, excluding documented upstream outages.
- At least one usable normalized job in relevant runs.
- No credential or response-body leakage.
- Duplicate rate understood and acceptable.
- At least occasional unique scored/selected jobs, not only duplicates of existing sources.
- Usage remains within documented quota and polling rules.

## 12. Deferred and Partnership-Only Sources

Do not implement these in this plan:

- **JSearch or another Google Jobs reseller:** overlaps SerpApi and adds duplicate traffic/cost.
- **Jobberman and MyJobMag scraping:** use SerpApi discovery until an official API, feed, or written
  partnership is available.
- **LinkedIn and Indeed scraping:** no unsupported scraping or browser automation.
- **Application submission APIs:** this phase discovers and ranks jobs; it does not automatically
  apply on the user's behalf.

If Jobberman or MyJobMag supplies an official feed later, implement it as another provider behind
the same protocol and contract suite.

## 13. Definition of Done

The provider expansion is complete when:

- All eight provider adapters are implemented behind feature flags.
- Bulk-feed APIs perform no more than one upstream refresh per configured cache scope and TTL.
- Every provider passes the shared contract suite and provider-specific unit tests.
- Geography comes only from explicit user preferences and configured fallbacks.
- Remote eligibility remains conservative and does not reject unknown evidence.
- Provider failures remain isolated and persist actionable safe error codes.
- Cross-provider duplicates collapse without losing observations or attribution.
- LangSmith shows safe provider inputs, outputs, cache behavior, and failure details.
- Railway and local configuration are documented.
- `make check` passes.
- Each provider has completed a measured, sequential rollout before being enabled by default.
