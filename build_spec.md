# Personalized LangGraph Job Search Notifier
## Production Build Specification for Codex

**Document purpose:** Give this file directly to Codex as the implementation specification for a production-quality, multi-user, personalized job-search notifier built with LangGraph.

**Target:** Python 3.12+  
**Primary orchestration:** LangGraph  
**Tracing / LLM observability:** LangSmith  
**Operational database:** PostgreSQL  
**API:** FastAPI  
**Configuration:** Pydantic v2 + pydantic-settings  
**Package management:** uv  
**Lint / format:** Ruff  
**Static type checking:** ty  
**Testing:** pytest + pytest-asyncio  
**Migrations:** Alembic  

---

# 1. Product Objective

Build a production-oriented job intelligence and notification system that can support one user initially but is designed from the beginning to support many independent users.

Each user may be personalized from one or more of:

- Uploaded CV/resume.
- Personal website.
- Portfolio website.
- Manually entered professional information.
- Desired job titles.
- Desired seniority.
- Preferred industries.
- Skills and technologies.
- Preferred locations.
- Remote / hybrid / onsite preference.
- Minimum compensation.
- Employment type preference.
- Excluded companies.
- Excluded titles.
- Required keywords.
- Excluded keywords.
- Maximum job-posting age.
- Minimum match score.
- Notification destination (`SearchPreferences.notification_email`).
- One or more independent schedules.

The application must search for jobs, normalize results, remove duplicates, deterministically filter bad matches, use an LLM to score nuanced job fit, persist the complete business history, rank results, and notify the user.

The high-level workflow is:

```text
User
 │
 ├── CV
 ├── Personal website
 ├── Manual career profile
 ├── Search preferences
 └── Schedule / notification settings
          │
          ▼
   Normalized Candidate Profile
          │
          ▼
       LangGraph Run
          │
          ├── Load profile
          ├── Generate search plan
          ├── Generate queries
          ├── Search providers
          ├── Normalize jobs
          ├── Deduplicate
          ├── Hard filter
          ├── AI score
          ├── Rank / select
          ├── Persist complete history
          ├── Generate notification
          └── Notify
```

## Critical architectural rule

**Do not build one LangGraph graph per user.**

There must be **one reusable graph**.

A run is given identifiers such as:

```text
user_id
search_run_id
schedule_id
```

The graph resolves the current profile, preferences, source configuration, job history, and notification settings from persistent storage.

---

# 2. Architectural Principles

Codex must follow these principles throughout the implementation.

1. **One reusable graph, many users.**
2. **PostgreSQL is the business system of record.**
3. **LangSmith is the workflow/LLM observability system, not the job-history database.**
4. **LangGraph orchestrates services; graph nodes should not contain large amounts of business logic.**
5. **Use deterministic Python for deterministic decisions.**
6. **Use LLMs only where semantic reasoning is useful.**
7. **Every LLM response at an application boundary must use structured output.**
8. **No free-form JSON parsing where a Pydantic model can be used.**
9. **All production Python must be strongly typed.**
10. **Avoid `Any` unless forced by a third-party boundary.**
11. **External providers must be abstracted behind Protocols/interfaces.**
12. **Every important result must be reproducible from stored version metadata.**
13. **Notifications must be idempotent.**
14. **Job-provider failures should degrade gracefully when possible.**
15. **CV/website information must not be unnecessarily repeated in logs or traces.**
16. **Configuration must come through Pydantic Settings rather than scattered `os.getenv()` calls.**
17. **All code must pass Ruff, Ruff format checking, ty, and pytest before being considered complete.**
18. **Each implementation phase must remain runnable and testable.**

---

# 3. Recommended Technology Stack

Use:

```text
Python 3.13+
LangGraph
LangChain model integrations as appropriate
LangSmith
FastAPI
Pydantic v2
pydantic-settings
SQLAlchemy 2
Alembic
PostgreSQL
asyncpg
httpx
uv
pytest
pytest-asyncio
Ruff
ty
```

Optional but useful:

```text
tenacity (only where framework retry facilities are not appropriate)
structlog or standard logging configured for JSON
beautifulsoup4 / selectolax for website parsing
pypdf / pymupdf for resume extraction
```

Do not add libraries simply because they are popular. Every dependency should have a clear purpose.

---

# 4. Repository Layout

Create a repository approximately like this:

```text
job-search-agent/
│
├── pyproject.toml
├── uv.lock
├── langgraph.json
├── .env.example
├── .gitignore
├── README.md
├── Makefile
├── Dockerfile
├── docker-compose.yml
│
├── migrations/
│   ├── env.py
│   └── versions/
│
├── src/
│   └── job_notifier/
│       ├── __init__.py
│       ├── main.py
│       ├── cli.py
│       ├── config.py
│       ├── constants.py
│       ├── exceptions.py
│       ├── logging.py
│       ├── dependencies.py
│       │
│       ├── api/
│       │   ├── app.py
│       │   ├── dependencies.py
│       │   ├── routes/
│       │   │   ├── users.py
│       │   │   ├── profiles.py
│       │   │   ├── schedules.py
│       │   │   ├── jobs.py
│       │   │   └── runs.py
│       │   └── schemas/
│       │
│       ├── auth/
│       │   ├── models.py
│       │   ├── dependencies.py
│       │   ├── verifier.py
│       │   └── providers/
│       │       └── auth0.py
│       │
│       ├── domain/
│       │   ├── models.py
│       │   ├── enums.py
│       │   ├── scoring.py
│       │   └── protocols.py
│       │
│       ├── personalization/
│       │   ├── service.py
│       │   ├── resume_parser.py
│       │   ├── website_parser.py
│       │   ├── profile_extractor.py
│       │   ├── profile_merger.py
│       │   └── prompts.py
│       │
│       ├── graph/
│       │   ├── graph.py
│       │   ├── state.py
│       │   ├── context.py
│       │   ├── routing.py
│       │   └── nodes/
│       │       ├── load_profile.py
│       │       ├── generate_queries.py
│       │       ├── search_jobs.py
│       │       ├── normalize_jobs.py
│       │       ├── deduplicate_jobs.py
│       │       ├── hard_filter_jobs.py
│       │       ├── score_jobs.py
│       │       ├── select_jobs.py
│       │       ├── persist_results.py
│       │       ├── build_notification.py
│       │       ├── send_notification.py
│       │       └── finalize.py
│       │
│       ├── search/
│       │   ├── service.py
│       │   ├── registry.py
│       │   ├── base.py
│       │   └── providers/
│       │       ├── adzuna.py
│       │       ├── serp_api.py
│       │       └── company_careers.py
│       │
│       ├── scoring/
│       │   ├── service.py
│       │   ├── hard_filters.py
│       │   ├── llm_scorer.py
│       │   ├── ranking.py
│       │   ├── schemas.py
│       │   └── prompts.py
│       │
│       ├── persistence/
│       │   ├── database.py
│       │   ├── orm.py
│       │   ├── unit_of_work.py
│       │   └── repositories/
│       │       ├── users.py
│       │       ├── profiles.py
│       │       ├── jobs.py
│       │       ├── runs.py
│       │       ├── schedules.py
│       │       └── notifications.py
│       │
│       ├── notifications/
│       │   ├── base.py
│       │   ├── service.py
│       │   ├── email.py
│       │   └── templates.py
│       │
│       ├── scheduling/
│       │   ├── service.py
│       │   ├── models.py
│       │   ├── dispatcher.py
│       │   ├── railway_scheduler.py
│       │   └── langsmith_scheduler.py
│       │
│       ├── llm/
│       │   ├── factory.py
│       │   ├── structured_output.py
│       │   └── prompts.py
│       │
│       └── observability/
│           ├── tracing.py
│           ├── metrics.py
│           └── metadata.py
│
└── tests/
    ├── unit/
    ├── integration/
    ├── graph/
    ├── contract/
    └── fixtures/
```

The exact file count may evolve, but preserve the separation of concerns.

---

# 5. Separation of Concerns

## 5.1 Domain layer

The domain layer contains business concepts and pure rules.

It must not import:

```text
FastAPI
SQLAlchemy ORM classes
LangSmith
OpenAI SDK
provider-specific HTTP clients
Railway APIs
```

Examples of domain objects:

```text
CandidateProfile
SearchPreferences
JobPosting
JobMatchScore
JobRecommendation
SearchQuery
FilterResult
JobSearchSchedule
Notification
```

## 5.2 Service/application layer

Services coordinate domain behavior.

Examples:

```text
ProfileService
JobSearchService
JobScoringService
JobHistoryService
NotificationService
ScheduleService
```

## 5.3 Infrastructure layer

Infrastructure contains:

```text
SQLAlchemy
PostgreSQL repositories
HTTP provider adapters
LLM integrations
email provider
LangSmith tracing integration
scheduler integration
```

## 5.4 LangGraph layer

LangGraph nodes coordinate services.

Avoid this:

```python
async def score_jobs_node(state):
    # 200 lines of business logic and direct API calls
```

Prefer this shape:

```python
async def score_jobs_node(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> dict[str, object]:
    results = await runtime.context.services.scoring.score_jobs(
        user_id=runtime.context.user_id,
        job_ids=state["candidate_job_ids"],
    )
    return {"scored_job_ids": [str(item.job_id) for item in results]}
```

---

# 6. User and Personalization Model

The application must distinguish between:

```text
WHO THE USER IS PROFESSIONALLY
```

and

```text
WHAT THE USER WANTS NEXT
```

These are not the same.

A CV may contain:

```text
Data Scientist
```

while the person's desired roles may be:

```text
Senior Data Scientist
Machine Learning Engineer
Applied AI Engineer
AI Architect
```

Do not infer desired job titles only from current/historical titles.

---

# 7. Candidate Profile

Create a Pydantic model approximately like:

```python
class CandidateProfile(BaseModel):
    profile_id: UUID
    user_id: UUID
    version: int

    headline: str | None = None
    summary: str | None = None

    current_titles: tuple[str, ...] = ()
    historical_titles: tuple[str, ...] = ()

    skills: tuple[str, ...] = ()
    technologies: tuple[str, ...] = ()
    industries: tuple[str, ...] = ()

    years_experience: float | None = None

    education: tuple[Education, ...] = ()
    certifications: tuple[Certification, ...] = ()
    achievements: tuple[str, ...] = ()
    experience: tuple[WorkExperience, ...] = ()

    source_ids: tuple[UUID, ...] = ()
```

All nested models must also be strongly typed.

---

# 8. Search Preferences

Create a separate model:

```python
class SearchPreferences(BaseModel):
    desired_titles: tuple[str, ...] = ()
    desired_seniority: tuple[str, ...] = ()
    desired_industries: tuple[str, ...] = ()

    preferred_locations: tuple[str, ...] = ()
    residence_country: str | None = None
    preferred_countries: tuple[str, ...] = ()
    work_authorization_countries: tuple[str, ...] = ()
    remote_work_countries: tuple[str, ...] = ()
    requires_visa_sponsorship: bool = False
    willing_to_relocate: bool = False
    location_policy: LocationPolicy = LocationPolicy.PREFER
    remote_preferences: tuple[WorkArrangement, ...] = ()

    minimum_salary: int | None = None
    salary_currency: str | None = None

    required_skills: tuple[str, ...] = ()
    preferred_skills: tuple[str, ...] = ()

    excluded_titles: tuple[str, ...] = ()
    excluded_companies: tuple[str, ...] = ()
    excluded_keywords: tuple[str, ...] = ()

    employment_types: tuple[EmploymentType, ...] = ()

    max_job_age_days: int = 7
    minimum_match_score: int = 75

    max_queries_per_run: int = 8
    max_jobs_to_score_per_run: int = 30
```

Validate sensible ranges.

---

# 9. Profile Sources

Create:

```python
class ProfileSourceType(StrEnum):
    RESUME = "resume"
    WEBSITE = "website"
    MANUAL = "manual"
```

Persist every source independently.

Example:

```text
User
 ├── resume.pdf
 ├── https://personal-site.example
 └── manual profile overrides
```

A normalized candidate profile is created from these sources.

---

# 10. CV / Resume Ingestion Pipeline

Implement:

```text
Upload
  ↓
Store source metadata
  ↓
Extract text
  ↓
Clean text
  ↓
Structured LLM extraction
  ↓
Validate with Pydantic
  ↓
Persist extracted representation
  ↓
Merge sources
  ↓
Create CandidateProfileVersion
```

Create structured output models such as:

```python
class ExtractedResumeProfile(BaseModel):
    titles: list[str]
    skills: list[str]
    technologies: list[str]
    industries: list[str]
    employment_history: list[WorkExperience]
    education: list[Education]
    certifications: list[Certification]
    achievements: list[str]
```

Do not request arbitrary JSON and then manually trust it.

Use model structured output validated by Pydantic.

The resume should be reprocessed only when its content changes or the extraction pipeline version changes.

Store:

```text
source_id
original filename
content hash
ingested_at
extractor_version
LLM model
prompt_version
```

---

# 11. Personal Website Ingestion

Support one or more user-provided URLs.

Pipeline:

```text
URL
 ↓
HTTP fetch
 ↓
HTML extraction
 ↓
Remove nav / footer / repeated boilerplate
 ↓
Relevant-text extraction
 ↓
Content hash
 ↓
Structured LLM extraction
 ↓
Persist ProfileSource
 ↓
Merge profile
```

Store:

```text
URL
fetched_at
HTTP status
content_hash
parser_version
extraction_prompt_version
```

Do not reprocess an unchanged website every weekly search.

Website fetch failures must not destroy the last known valid profile.

---

# 12. Profile Merge Precedence

Use deterministic precedence.

Recommended order:

```text
Manual user-entered facts / preferences
             ↓ highest
Explicit resume facts
             ↓
Explicit website facts
             ↓
LLM-inferred attributes
             ↓ lowest
```

Rules:

- Manual desired titles override inferred desired titles.
- Manual location preferences override all inference.
- Manual salary requirements override inference.
- Explicit skills from resume and website may be unioned.
- Preserve source provenance.
- Do not silently invent years of experience if dates are incomplete.
- Do not infer sensitive personal characteristics.

---

# 13. Profile Versioning

Every material profile change creates a new immutable version:

```text
profile_version = 1
profile_version = 2
profile_version = 3
```

Every job evaluation must record:

```text
profile_version
prompt_version
model_name
scoring_policy_version
graph_version
```

This makes historical scoring explainable.

---

# 14. Runtime Context

Do not place infrastructure clients in mutable graph state.

Use a typed runtime context similar to:

```python
@dataclass(frozen=True, slots=True)
class RunContext:
    user_id: UUID
    search_run_id: UUID
    schedule_id: UUID | None
    trigger_type: TriggerType
    services: ServiceContainer
```

Use LangGraph runtime context / `context_schema` for per-run identifiers and dependencies.

---

# 15. LangGraph State

Keep graph state small and serializable.

Example:

```python
class JobSearchState(TypedDict, total=False):
    profile_id: str
    profile_version: int

    generated_queries: list[SearchQuery]

    raw_job_refs: list[str]
    normalized_job_ids: list[str]
    candidate_job_ids: list[str]
    scored_job_ids: list[str]
    selected_job_ids: list[str]

    notification_ids: list[str]

    search_started_at: str
    search_completed_at: str

    warnings: list[str]
```

Avoid storing:

- Entire resume bytes.
- Huge HTML pages.
- Full historical job database.
- Secrets.
- Large provider payloads.

Persist those in the appropriate store.

---

# 16. Graph Workflow

Implement using LangGraph `StateGraph`.

Target:

```text
START
  │
  ▼
load_user_profile
  │
  ▼
create_search_plan
  │
  ▼
generate_queries
  │
  ▼
search_sources
  │
  ▼
normalize_jobs
  │
  ▼
deduplicate_jobs
  │
  ▼
hard_filter_jobs
  │
  ▼
score_jobs
  │
  ▼
rank_and_select
  │
  ▼
persist_results
  │
  ├──────── no selected jobs ────────┐
  │                                  │
  ▼                                  ▼
build_notification                finalize
  │                                  │
  ▼                                  │
send_notification                   │
  │                                  │
  └───────────────┬──────────────────┘
                  ▼
               finalize
                  │
                  ▼
                 END
```

Each node should be small.

---

# 17. Query Generation

The LLM should generate a bounded plan of conventional target titles and optional location/remote
hypotheses. Provider retrieval should optimize for recall: application code must set `terms` to
exactly `target_title`, regardless of any extra keywords returned by the model. Skills,
technologies, qualifications, industries, locations, and remote-work wording belong in their
structured fields or in downstream hard filtering and semantic scoring, not in provider query
terms.

Model:

```python
class SearchQuery(BaseModel):
    query_id: UUID
    terms: str
    target_title: str
    location: str | None = None
    remote_only: bool = False
    rationale: str
```

Example outputs:

```text
Senior Data Scientist
Machine Learning Engineer
Applied AI Engineer
Senior NLP Engineer
```

Equivalent title aliases may be separate queries, but two generated queries with the same title,
location, and remote flag are duplicates even when the model proposes different keyword bundles.
Provider adapters must use `target_title` as their keyword query and use separate provider
parameters for geography. They must not append `remote` to the query string; work-arrangement
preferences are applied after retrieval by deterministic hard filters.

Configuration:

```text
MAX_SEARCH_QUERIES=8
```

The number must be configurable per system and optionally per user.

Avoid unbounded query generation.

---

# 18. Search Provider Abstraction

Mandatory protocol:

```python
class JobSearchProvider(Protocol):
    @property
    def name(self) -> str: ...

    async def search(
        self,
        request: JobSearchRequest,
    ) -> Sequence[RawJob]: ...
```

Implement provider registry:

```text
AdzunaProvider
SerpApiProvider
HimalayasProvider
CompanyCareerProvider
FutureProvider
```

The graph talks to:

```text
JobSearchService
```

not directly to individual providers.

Provider configuration should control:

```text
enabled/disabled
priority
rate limits
timeout
max results
country
provider-specific options
```

---

# 19. Provider Failure Isolation

One provider failure should not normally terminate the run.

Example:

```text
Adzuna       ✓
SERP search  timeout
Company feed ✓
```

Continue with the successful sources.

Record the search run as:

```text
partial_success
```

when appropriate.

Persist the error at the provider-run level.

Fatal examples:

```text
cannot load user
cannot load current profile
database unavailable
invalid required configuration
```

---

# 20. Canonical Job Model

All providers must normalize into:

```python
class JobPosting(BaseModel):
    id: UUID

    external_id: str | None = None
    source: str

    company_name: str
    title: str
    location: str | None = None

    remote_type: WorkArrangement | None = None
    remote_eligibility_scope: RemoteEligibilityScope = RemoteEligibilityScope.UNKNOWN
    remote_eligible_countries: tuple[str, ...] = ()
    visa_sponsorship: VisaSponsorship = VisaSponsorship.UNKNOWN

    description: str

    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None

    posted_at: datetime | None = None
    discovered_at: datetime

    canonical_url: str

    employment_type: EmploymentType | None = None

    content_hash: str
    canonical_key: str
```

Normalize whitespace, URL tracking parameters, common title variants, location representations, and provider-specific data.

---

# 21. Deduplication

Perform deduplication at two levels.

## Within current run

The same posting may appear because multiple generated queries find it.

## Across historical runs

The same posting may be rediscovered next week.

Create a deterministic fingerprint using a combination of:

```text
external provider ID when trustworthy
normalized company
normalized title
normalized location
canonicalized URL
description/content hash
```

Do not rely on URL alone.

Persist an observation even when the canonical job already exists.

---

# 22. Deterministic Hard Filtering

Do not use an LLM for obvious rejection rules.

Examples:

```text
job too old
country excluded
company excluded
title explicitly excluded
internship excluded
contract role excluded
salary definitely below minimum
onsite when remote-only is mandatory
remote role explicitly restricted away from the candidate's work country
required country mismatch for an onsite/hybrid role
relocation required when the candidate will not relocate
visa sponsorship explicitly unavailable when the candidate requires it
missing a mandatory keyword
employment type not allowed
```

Return a structured result:

```python
class FilterResult(BaseModel):
    accepted: bool
    reasons: tuple[str, ...]
```

Persist every rejection reason.

---

# 23. AI Job-Fit Scoring

Only jobs surviving hard filtering go to the LLM.

Default scoring weights:

| Dimension | Weight |
|---|---:|
| Skills match | 30 |
| Experience match | 20 |
| Role/title alignment | 15 |
| Seniority | 10 |
| Industry/domain alignment | 10 |
| Location/work arrangement | 5 |
| Compensation | 5 |
| Career trajectory | 5 |
| **Total** | **100** |

Weights must be configuration, not embedded only in prose prompts.

---

# 24. Structured Scoring Output

Create:

```python
class JobMatchScore(BaseModel):
    total_score: int

    skills_score: int
    experience_score: int
    title_score: int
    seniority_score: int
    industry_score: int
    location_score: int
    compensation_score: int
    trajectory_score: int

    strengths: tuple[str, ...]
    gaps: tuple[str, ...]
    missing_required_skills: tuple[str, ...]

    recommendation: JobRecommendation
    explanation: str

    model_name: str
    prompt_version: str
    scoring_policy_version: str
```

Enum:

```python
class JobRecommendation(StrEnum):
    STRONG_APPLY = "strong_apply"
    APPLY = "apply"
    CONSIDER = "consider"
    SKIP = "skip"
```

Validate total/component ranges.

---

# 25. Parallel Scoring

Do not score jobs sequentially.

Use bounded concurrency.

Conceptually:

```text
                 ┌─ score job 1 ─┐
filtered jobs ───┼─ score job 2 ─┼── aggregate
                 ├─ score job 3 ─┤
                 └─ score job n ─┘
```

LangGraph fan-out / `Send` may be used.

Configuration:

```text
MAX_SCORING_CONCURRENCY=5
MAX_JOBS_TO_SCORE_PER_RUN=30
```

Use a semaphore or framework-native concurrency controls as appropriate.

---

# 26. Ranking and Selection

After scoring:

1. Remove jobs below the user's minimum score.
2. Rank by total score.
3. Break ties with deterministic secondary criteria such as recency.
4. Limit notification volume.

Example:

```text
90–100  Excellent / strong apply
80–89   Strong match
70–79   Consider
<70     Do not notify by default
```

The actual threshold must be user-configurable.

---

# 27. Persistent Database

PostgreSQL is the authoritative business-history store.

At minimum create:

```text
users
user_identities
profile_sources
candidate_profiles
candidate_profile_versions
search_preferences
notification_preferences
schedules
search_runs
search_queries
search_provider_runs
jobs
job_observations
job_filter_results
job_evaluations
notifications
```

Use SQLAlchemy 2 typed mappings.

Use Alembic for migrations.

---

# 28. Search Runs

`search_runs` should contain fields similar to:

```text
id
user_id
schedule_id
profile_id
profile_version

trigger_type

started_at
completed_at
status

queries_generated
jobs_received
jobs_normalized
jobs_duplicate
jobs_filtered_out
jobs_scored
jobs_selected
notifications_sent

graph_version
configuration_version

langsmith_trace_id

error_code
error_message
```

Statuses should be a typed enum such as:

```text
pending
running
success
partial_success
failed
```

---

# 29. Job Observation History

Do not overwrite historical discovery information.

Use:

```text
jobs
```

for canonical jobs.

Use:

```text
job_observations
```

for each time a job is discovered.

Example:

```text
canonical job 123

Aug 20 -> query A -> SERP provider
Aug 21 -> company-careers provider
Aug 27 -> query B -> SERP provider
```

This enables coverage analysis and historical debugging.

---

# 30. Job Evaluation History

Every evaluation should store:

```text
job_id
user_id
search_run_id
profile_version
score
component scores
recommendation
strengths
gaps
explanation
model_name
prompt_version
scoring_policy_version
evaluated_at
```

Do not overwrite previous evaluations if the same job is rescored under a changed profile or scoring policy.

---

# 31. Notification Idempotency

A retry after sending a notification must not send it again.

Create a stable idempotency key such as:

```text
user_id
+ job_id
+ notification_type
+ notification_window
```

Or create a digest notification key based on:

```text
user_id
+ search_run_id
+ channel
```

Persist notification intent/status before and after provider execution.

For the initial ranked digest, use exactly:

```text
email-digest-v1:{user_id}:{search_run_id}
```

The database is the delivery authority. Create or reuse the notification intent, atomically claim
only a `pending` or `failed` intent as `sending`, and then call the provider. A concurrent worker
that observes `sending` or `sent` must not call the provider. Also pass the stable key to providers
that support their own idempotency header.

Statuses:

```text
pending
sending
sent
failed
```

Store provider message ID if available.

---

# 32. Notification Provider Abstraction

Create:

```python
class NotificationProvider(Protocol):
    async def send(
        self,
        notification: Notification,
    ) -> NotificationResult: ...
```

Initial implementation:

```text
EmailNotificationCoordinator
ResendEmailProvider
```

Future providers can include:

```text
Slack
Teams
SMS
Telegram
Push
```

No LangGraph redesign should be required to add a provider.

---

# 33. Notification Content

Do not send a raw dump of job descriptions.

Create a concise ranked digest.

Example:

```text
5 strong matches found

1. Senior Applied AI Engineer — Company X
   Match: 94%

   Why it fits:
   • Strong Python/LLM alignment
   • Azure deployment experience fits
   • Seniority aligns

   Possible gap:
   • Kubernetes preferred

   Salary: $170k–$205k
   Posted: 6 hours ago

   View job
```

Include canonical job links.

---

# 34. LangSmith Observability

Use LangSmith for detailed execution and LLM tracing.

The target trace hierarchy should resemble:

```text
job_search_run
│
├── load_profile
│
├── generate_search_plan
│   └── llm.generate_queries
│
├── execute_search
│   ├── provider.adzuna
│   ├── provider.serp
│   └── provider.company_sites
│
├── normalize_jobs
│
├── deduplicate_jobs
│
├── hard_filter
│
├── score_jobs
│   ├── score_job.job_123
│   │   └── llm.score
│   ├── score_job.job_456
│   │   └── llm.score
│   └── score_job.job_789
│       └── llm.score
│
├── rank_jobs
│
├── persist_jobs
│
└── notify
    └── email
```

Instrument non-LangChain functions with LangSmith tracing where useful.

---

# 35. LangSmith Metadata

Attach metadata to the root trace.

Example:

```python
{
    "user_id": str(user_id),
    "search_run_id": str(search_run_id),
    "profile_version": profile_version,
    "schedule_id": str(schedule_id) if schedule_id else None,
    "environment": settings.environment.value,
    "graph_version": GRAPH_VERSION,
    "trigger_type": trigger_type.value,
}
```

Tags:

```text
environment:prod
workflow:job-search
trigger:scheduled
```

Do not use names or email addresses as trace tags.

---

# 36. PostgreSQL ↔ LangSmith Correlation

Generate `search_run_id` before graph invocation.

Use it in:

```text
PostgreSQL
LangGraph runtime context
LangSmith metadata
structured logs
notification records
```

The database should store the LangSmith root trace/run identifier when available.

This provides:

```text
PostgreSQL SearchRun
         │
         │ search_run_id / trace ID
         ▼
LangSmith trace
```

---

# 37. Privacy and Tracing Rules

Do not unnecessarily trace:

```text
full CV text
email addresses
phone numbers
API keys
authorization headers
full personal website HTML
```

Prefer metadata such as:

```text
profile_id
profile_version
skill_count
experience_count
job_id
search_run_id
```

If prompt tracing includes personal data, configure LangSmith privacy/redaction settings appropriately.

Profile-extraction failures must use a privacy-safe structured trace shape containing:

```text
error_code
error_origin
cause_type
detail
model
retryable
provider_status_code when available
```

The controlled detail must identify provider, parsing, response-validation, or source-validation
failures without exporting raw provider messages, model output, prompts, CV text, or website text.
Use a new trace-schema version when replacing the error payload shape.

---

# 38. Structured Application Logging

LangSmith is not a replacement for application logs.

Emit JSON logs with fields such as:

```text
timestamp
level
service
environment
user_id
search_run_id
schedule_id
job_id
provider
operation
duration_ms
status
error_type
```

Never log secrets.

The three systems answer different questions:

```text
PostgreSQL
    -> What happened from a business perspective?

LangSmith
    -> What happened inside the AI/workflow?

Application logs
    -> What happened operationally?
```

---

# 39. Scheduling Requirements

Each user may have multiple schedules.

Examples:

```text
User A:
  Monday 07:00
  Wednesday 12:30
  Friday 17:00

User B:
  Sunday 09:30

User C:
  Monday 08:00
```

Create:

```python
class JobSearchSchedule(BaseModel):
    id: UUID
    user_id: UUID
    profile_id: UUID

    timezone: str
    local_cron_expression: str

    enabled: bool = True

    last_run_at: datetime | None = None
    next_run_at: datetime | None = None
```

Always retain the IANA timezone, e.g.:

```text
America/New_York
Europe/Athens
Africa/Lagos
```

Do not store only a UTC offset because DST changes.

---

# 40. Recommended Scheduling Architecture

## Authentication boundary

Authentication protects the human-facing management/control plane. It must not be part of the
scheduled execution path.

A user authenticates when initially configuring or later managing their profile, preferences, and
schedules. After authentication, the API maps the verified external identity to the application's
internal `user_id`. Do not store a user's Auth0 access token for later scheduled runs.

Weekly execution uses persisted internal identifiers and application-owned service credentials:

```text
One-time / occasional control-plane access

User -> Auth0 -> FastAPI -> internal user_id -> profile/preferences/schedule

Recurring execution

Railway cron -> dispatcher CLI -> PostgreSQL due schedules -> LangGraph(user_id, schedule_id)
```

The preferred Railway cron entry point is an internal process command such as:

```bash
uv run job-notifier dispatch-due
```

The command should call application services directly. It does not need a user access token and
must not impersonate a user.

If an external scheduler must invoke an HTTP endpoint instead, protect that endpoint using a
separate machine-to-machine client-credentials identity with a narrow permission such as
`runs:dispatch`. Never reuse a human user's token for scheduler authentication.

## Small / initial deployment

For a small number of users, use Railway Cron or LangSmith Deployment cron.

## Scalable architecture

Prefer a single scheduler/dispatcher as the source of scheduling logic.

Flow:

```text
Cron trigger
    │
    ▼
dispatcher
    │
    ▼
SELECT schedules
WHERE next_run_at <= now()
    │
    ▼
claim schedules transactionally
    │
    ▼
invoke LangGraph run(s)
    │
    ▼
calculate next_run_at
```

For distributed workers, use transactional locking such as:

```sql
FOR UPDATE SKIP LOCKED
```

to avoid duplicate execution.

The scheduling database remains the source of truth.

---

# 41. Railway Scheduling

Railway Cron Jobs run a command on a crontab schedule and expect the process to exit when complete.

Important:

- Railway cron is evaluated in UTC.
- Convert the user's timezone-aware schedule to the next UTC execution.
- For dynamic multi-user schedules, use a dispatcher rather than one deployment per user once the number of users grows.
- The cron process must close DB connections and exit.
- A still-running previous cron can cause a later scheduled run to be skipped.

For a once-per-week search, this is a good low-cost deployment option.

---

# 42. LangSmith Deployment Scheduling

If using managed LangSmith Deployment:

- Keep one reusable deployed graph.
- Store per-user schedules independently.
- Invoke the graph with identifiers only.
- Do not serialize the full profile into cron configuration.
- Convert local scheduling requirements correctly because managed cron scheduling is UTC-based.
- Keep PostgreSQL as the business source of truth.

Example invocation payload conceptually:

```json
{
  "user_id": "...",
  "schedule_id": "...",
  "trigger_type": "scheduled"
}
```

---

# 43. Manual "Run Now"

Expose a manual invocation endpoint:

```text
POST /me/search
```

This should create a new `search_run_id`, then invoke the same graph used by scheduled execution.

Resolve `user_id` from the authenticated principal. Do not trust a caller-supplied user identifier
as evidence of ownership.

Never maintain separate manual and scheduled workflows.

---

# 44. Pydantic Configuration

Create a central settings tree.

Example:

```python
class Settings(BaseSettings):
    environment: Environment

    database: DatabaseSettings
    llm: LLMSettings
    langsmith: LangSmithSettings
    search: SearchSettings
    notifications: NotificationSettings
    scheduling: SchedulingSettings
```

Example nested model:

```python
class LLMSettings(BaseModel):
    provider: str
    base_url: str
    query_model: str
    scoring_model: str
    summarization_model: str
    temperature: float = 0.0
    max_concurrency: int = 5
```

Only the configuration layer interprets environment variables.

Do not scatter:

```python
os.getenv(...)
```

throughout the code.

---

# 45. Environment File

Provide `.env.example`.

Example:

```text
APP_ENV=development

DATABASE_URL=

# Required when the management API is exposed. May be false only for local development or a
# deployment that has no public management API listener.
AUTH_REQUIRED=false
AUTH_PROVIDER=auth0
AUTH0_ISSUER=https://YOUR_TENANT_REGION.auth0.com/
AUTH0_AUDIENCE=https://api.job-notifier.example
AUTH0_JWKS_URL=https://YOUR_TENANT_REGION.auth0.com/.well-known/jwks.json
AUTH0_ALGORITHM=RS256

# Used by a browser application or server-side web session, not for ordinary API JWT validation.
AUTH0_CLIENT_ID=
AUTH0_CLIENT_SECRET=

OPENAI_API_KEY=
OPENAI_BASE_URL=https://api.hcnsec.cn/v1
QUERY_MODEL=auto
SCORING_MODEL=auto
SUMMARIZATION_MODEL=auto
PROFILE_EXTRACTION_MODEL=auto

LANGSMITH_TRACING=true
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=job-notifier-dev

SERPAPI_API_KEY=
ADZUNA_APP_ID=
ADZUNA_APP_KEY=

EMAIL_ENABLED=false
EMAIL_PROVIDER=resend
RESEND_API_KEY=
EMAIL_FROM=Job Notifier <jobs@notify.example.com>
RESEND_BASE_URL=https://api.resend.com
RESEND_TIMEOUT_SECONDS=10
RESEND_MAX_RESPONSE_BYTES=1000000
RESEND_RETRY_ATTEMPTS=3
RESEND_RETRY_BACKOFF_SECONDS=0.5

MAX_SEARCH_QUERIES=8
MAX_JOBS_TO_SCORE=30
MAX_SCORING_CONCURRENCY=5
DEFAULT_MINIMUM_SCORE=75
```

Never commit `.env`.

---

# 46. LLM Factory

Create one model construction layer.

Example:

```text
llm/factory.py
```

Business code should request logical model roles:

```text
query_generator
profile_extractor
job_scorer
notification_summarizer
```

Do not instantiate provider SDK clients throughout graph nodes.

This makes model replacement and testing easy.

The initial Railway deployment uses the OpenAI SDK with the OpenAI-compatible base URL
`https://api.hcnsec.cn/v1` and sets every logical model role to `auto`. `OPENAI_API_KEY` contains a
key issued by that provider. Keep the base URL configurable so the application can return to the
official OpenAI endpoint or another compatible provider without changing business code. Any
replacement endpoint and selected model must support the Responses API and Structured Outputs.

---

# 47. Prompt Versioning

Prompts must be named and versioned.

Examples:

```text
generate_queries_v2
extract_resume_v1
extract_website_v1
score_job_v1
notification_summary_v1
```

Every persisted evaluation must include the prompt version.

Do not silently edit a prompt while keeping the same version identifier.

---

# 48. Retry Policies

Apply retry logic around transient boundaries:

```text
LLM calls
job provider HTTP calls
website fetches
email provider calls
transient database failures
```

Do not blindly retry:

```text
401/403 authentication problems
invalid URL
invalid persisted configuration
schema validation failure caused by deterministic bad data
```

Use exponential backoff with bounded retries.

LangGraph retry policies may be used at node boundaries.

---

# 49. Timeouts

Every external network request must have explicit timeouts.

No default unbounded HTTP calls.

Settings should include:

```text
connect timeout
read timeout
overall provider timeout
LLM timeout
```

Record timeouts distinctly from other provider failures.

---

# 50. Ruff Configuration

Configure Ruff in `pyproject.toml`.

Use Ruff as formatter and linter.

Suggested families to consider:

```text
E
F
W
I
B
UP
SIM
ASYNC
C4
RUF
N
PERF
```

Do not enable every rule indiscriminately.

Required checks:

```bash
uv run ruff check .
uv run ruff format --check .
```

Provide an auto-fix command:

```bash
uv run ruff check . --fix
uv run ruff format .
```

---

# 51. ty Static Type Checking

Configure `ty` in `pyproject.toml`.

Production functions must be typed.

Prefer:

```python
async def search_jobs(
    request: JobSearchRequest,
) -> Sequence[RawJob]: ...
```

Avoid:

```python
async def search_jobs(request): ...
```

Prefer:

```python
list[JobPosting]
dict[str, str]
tuple[str, ...]
```

over bare collection types.

Use Protocols for provider interfaces.

Run:

```bash
uv run ty check
```

with zero production-code errors.

---

# 52. pyproject.toml

`pyproject.toml` should centrally define:

```text
project metadata
Python version
dependencies
development dependencies
pytest config
Ruff config
ty config
build system
```

Use `uv.lock` and commit it.

CI should install from the lock.

---

# 53. Testing Strategy

Create four primary layers.

## Unit tests

No real:

```text
network
LLM
email
Postgres
```

Test:

```text
normalization
URL canonicalization
fingerprinting
deduplication
hard filters
ranking
profile merging
score validation
schedule calculation
idempotency-key generation
JWT claim validation using local test keys
permission checks
```

## Integration tests

Test:

```text
Postgres repositories
Alembic migrations
provider adapters
email adapter
API endpoints
external identity mapping
cross-user authorization denial
```

Use ephemeral/test infrastructure.

Normal tests must not call live Auth0. Generate deterministic local signing keys and serve a fake
JWKS response. Optional live Auth0 smoke tests must be marked `live` and excluded from normal CI.

## Graph tests

Compile and execute the graph with fake services.

Test:

```text
no jobs found
all jobs filtered
jobs scored and selected
notification sent
notification already sent
one provider fails
all providers fail
LLM scoring fails partially
profile loading fails
```

## Contract tests

Every `JobSearchProvider` implementation must pass the same behavioral contract tests.

---

# 54. LLM Tests

Normal unit tests must not call live LLMs.

Use deterministic fake responses.

Create optional live tests marked:

```python
@pytest.mark.live
```

Live tests should be excluded from normal PR CI unless explicitly enabled.

---

# 55. Golden Scoring Tests

Create fixture jobs representing:

```text
excellent match
good match
weak match
wrong seniority
wrong geography
missing mandatory skill
compensation mismatch
```

Expected ranges can begin as:

```text
excellent >= 85
good      70–89
poor      < 60
```

These are not enough to prove model quality, but they catch prompt regressions.

Later, mirror these examples into LangSmith evaluations.

---

# 56. Alembic

Use Alembic migrations.

Do not silently create production tables during application startup.

Migration filenames must use this format:

```text
YYYY-MM-DD_<12-character revision>_<snake_case_description>.py
```

Example:

```text
2025-05-04_f6398a917bbd_initial_commit.py
```

Configure Alembic's `file_template` so newly generated revisions follow the convention
automatically. The date must be the UTC creation date, the revision segment must match the
migration's Alembic `revision` value, and the final segment must be a concise snake-case slug.
Do not use sequential-only filenames such as `0001_initial.py`.

Provide:

```bash
make db-upgrade
```

which runs:

```bash
uv run alembic upgrade head
```

---

# 57. FastAPI Management API

Provide endpoints approximately like:

```text
GET    /me

POST   /me/resume
POST   /me/websites

GET    /me/profile
PUT    /me/preferences

POST   /me/schedules
GET    /me/schedules
PATCH  /me/schedules/{id}
DELETE /me/schedules/{id}

POST   /me/search

GET    /me/runs
GET    /me/jobs

GET    /me/runs/{id}
GET    /me/jobs/{id}

# Administrative endpoints require an explicit admin permission.
POST   /admin/users
PATCH  /admin/users/{id}
```

Use Pydantic request/response schemas.

Profile-extraction HTTP failures must return `detail`, `error_code`, `error_origin`, and
`retryable`. Map invalid structured LLM output and non-retryable upstream failures to `502`,
transient provider connection/timeout/rate-limit failures to `503`, and empty or professionally
unusable source content to `422`. Do not return the model name, SDK exception message, provider
response body, or raw model output through the management API.

Do not expose ORM models directly.

Prefer `/me` routes for ordinary users so ownership is derived from the verified principal. If a
route contains a user identifier, the API must verify that the identifier matches the current user
or that the principal has an explicit administrative permission.

---

# 58. Job History Queries

The application layer must support queries such as:

```text
All jobs discovered for a user in the last 30 days.
Jobs scored above 80.
Jobs found but never notified.
Jobs rediscovered multiple times.
Jobs rejected for compensation.
Jobs rejected for location.
Jobs found during a specific run.
The queries that produced a particular job.
The source providers that produced a particular job.
Historical scores for one job.
Jobs notified but never rediscovered.
```

This is why job observations and evaluations must be append-only/history-oriented.

---

# 59. Deployment Option A — Lean / Recommended Initially

Use this if the application runs approximately weekly and is initially used by a small number of people.

```text
GitHub repository
      │
      ▼
Railway
 ├── scheduled dispatcher / job runner
 └── optional FastAPI management service
      │
      ▼
PostgreSQL
(Railway or a serverless Postgres such as Neon)
      │
      ├── OpenAI API
      ├── Job-search API
      ├── Resend
      └── LangSmith tracing
```

Recommended initial choices:

```text
Compute/scheduler: Railway Hobby
Database: Neon Free or low-usage managed Postgres
Tracing: LangSmith Developer
Email: Resend Free
LLM: small capable model for query generation/scoring
Search: free API tier while usage is low
```

Advantages:

```text
very low fixed cost
simple
good enough for weekly background jobs
full LangSmith tracing
easy to migrate later
```

Trade-off:

```text
LangGraph execution is self-hosted rather than using managed LangSmith Deployment.
```

---

# 60. Deployment Option B — Managed LangSmith Deployment

Use this if managed LangGraph deployment and built-in managed cron execution are more important than minimum cost.

```text
FastAPI / profile service
          │
          ▼
PostgreSQL
          ▲
          │
LangSmith Deployment
    │
    ├── managed LangGraph execution
    ├── managed cron
    └── LangSmith traces
```

Current LangSmith Plus pricing should be checked before deployment.

This is operationally cleaner but has a higher fixed monthly platform cost than the lean setup.

---

# 61. Docker

Provide a production Dockerfile.

Requirements:

- Multi-stage build where useful.
- Non-root execution.
- Use `uv`.
- Reproducible install using lock file.
- Small runtime image.
- Healthcheck for API deployment.
- No secrets baked into image.

---

# 62. Local Development

Provide `docker-compose.yml` for local PostgreSQL.

Typical commands:

```bash
uv sync
docker compose up -d postgres
uv run alembic upgrade head
uv run uvicorn job_notifier.api.app:app --reload
```

Also document how to run one graph invocation locally.

---

# 63. Makefile

Provide:

```text
make install
make format
make lint
make typecheck
make test
make test-unit
make test-integration
make check
make dev
make api
make graph
make db-upgrade
make docker-build
```

`make check` must execute all required code-quality gates.

---

# 64. CI/CD

Create GitHub Actions CI.

Required PR pipeline:

```text
checkout
  ↓
install uv
  ↓
uv sync --locked
  ↓
ruff format --check .
  ↓
ruff check .
  ↓
ty check
  ↓
pytest
  ↓
docker build
```

No deployment if a gate fails.

Production deployment should occur only from the intended protected branch/tag workflow.

---

# 65. Metrics

Track at least:

```text
search runs per day/week
run success rate
partial-success rate
run duration

queries generated
provider searches
provider latency
provider error rate

jobs discovered
unique jobs
duplicate rate
hard-filter rate
jobs scored
jobs selected
average score

LLM calls
LLM latency
LLM input tokens
LLM output tokens
LLM cost estimate
LLM error rate

notifications sent
notification failure rate
```

---

# 66. Security

Do not log:

```text
API keys
auth headers
full CV text
email addresses where not necessary
phone numbers
full raw personal website HTML
```

Secrets must come from environment/secrets management.

Ensure every user-owned repository query is scoped by `user_id`.

Do not permit a user to access another user's:

```text
profile
jobs
search runs
schedules
notifications
```

## 66.1 Authentication and authorization architecture

Use managed OpenID Connect for the human-facing management API. The recommended initial provider
is Auth0, but keep provider-specific SDKs and claims behind an application-owned verifier interface
so the domain and repository layers do not depend on Auth0.

Authentication answers:

```text
Who is making this management request?
```

Authorization answers:

```text
May this principal perform this action on this specific user's resource?
```

Repository scoping remains mandatory even after a token has been validated.

### Deployment modes

For the initial single-user scheduled deployment, Auth0 may be deferred while there is no public
management API or browser UI. Bootstrap the internal user and schedule through a trusted CLI or
deployment-time command.

`AUTH_REQUIRED=false` is permitted only for:

```text
local development
tests
a worker-only deployment with no public management listener
```

Never expose profile, schedule, job-history, run-history, or manual-run endpoints publicly with
authentication disabled. When the management API is deployed, production startup must fail closed
if authentication is disabled or its issuer/audience configuration is incomplete.

### External-to-internal identity mapping

Auth0 owns login credentials and authentication sessions. PostgreSQL owns the application's users,
profiles, preferences, schedules, and history.

Create an append-safe identity mapping table approximately like:

```text
user_identities
├── id UUID primary key
├── user_id UUID foreign key -> users.id
├── provider string                 # "auth0"
├── issuer string                   # validated JWT iss
├── subject string                  # validated JWT sub
├── created_at timestamptz
├── last_seen_at timestamptz
└── UNIQUE(provider, issuer, subject)
```

Do not use email address as the durable identity key. Emails can change, and separate Auth0
connections can produce distinct identities with the same email. Use the validated `(issuer, sub)`
pair and map it to the application's UUID `user_id`.

Represent the authenticated result using an application-owned type similar to:

```python
@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    issuer: str
    subject: str
    user_id: UUID | None
    permissions: frozenset[str]
    principal_type: PrincipalType  # user or service
```

Never pass the raw JWT deeper than the authentication boundary.

### Access-token verification

The FastAPI authentication dependency must:

1. Read a Bearer access token from the `Authorization` header.
2. Require the configured signing algorithm (`RS256` initially); never trust the token header to
   choose arbitrary algorithms.
3. Resolve the signing key from the configured Auth0 JWKS endpoint with bounded caching and key
   rotation support.
4. Verify the signature, issuer, API audience, expiration, and not-before claims.
5. Reject an ID token presented as API authorization; the API accepts an access token minted for
   its configured audience.
6. Convert the validated claims into `AuthenticatedPrincipal`.
7. Resolve `(issuer, subject)` to an internal active user for user endpoints.
8. Return `401 Unauthorized` for missing, invalid, expired, or incorrectly targeted tokens.
9. Return `403 Forbidden` for a valid principal lacking the required permission.

Do not call the Auth0 Management API on every request. Normal request authentication should use
locally validated JWTs and cached public signing keys.

### Authorization rules

Use permissions for action-level authorization and internal `user_id` checks for resource-level
authorization.

Suggested permissions:

```text
profile:read
profile:write
schedules:read
schedules:write
jobs:read
runs:read
runs:create
users:admin
runs:dispatch       # machine-to-machine only
```

A permission such as `jobs:read` does not allow reading every user's jobs. It allows the action;
the repository query must still be scoped to the principal's internal `user_id`.

Prefer `/me/...` routes for normal users. Administrative routes must require `users:admin` and must
not reuse ordinary user dependencies accidentally.

### Scheduled execution and service identities

Human access tokens are short-lived and must not be persisted in schedules, graph state, or search
runs. A weekly run continues without the user being logged in because it is application-owned work
authorized by the persisted enabled schedule.

The dispatcher must:

```text
load due enabled schedules
verify the local user is active
create a search run using internal identifiers
invoke the reusable graph
persist results and send notifications
exit cleanly
```

Signing out of Auth0 does not disable an existing schedule. Account blocking, deletion, or a user
request to stop processing must explicitly set the local user and/or schedules inactive. Define an
administrative synchronization or account-lifecycle process before public launch.

If an HTTP dispatch endpoint is unavoidable, create a distinct Auth0 Machine-to-Machine
application, grant only `runs:dispatch`, validate its client-credentials access token as a service
principal, and do not map it to a human `user_id`.

## 66.2 Auth0 setup checklist

Use this checklist when the management API or UI is introduced.

### 1. Create the tenant

1. Create an Auth0 account and tenant.
2. Choose the tenant region nearest the deployment and record the tenant domain.
3. Keep separate development and production tenants when the selected Auth0 plan and operational
   needs justify it. At minimum, use separate Auth0 Applications and separate secrets.

Official starting point: <https://auth0.com/docs/get-started>

### 2. Register the FastAPI resource server

In Auth0, create an API/resource server with values similar to:

```text
Name: Job Notifier API
Identifier / audience: https://api.job-notifier.example
Signing algorithm: RS256
```

The identifier is a stable audience string and does not have to be a browsable URL. Do not change
it silently after clients and production configuration depend on it.

Add the action permissions listed above. Reserve `users:admin` and `runs:dispatch` for principals
that genuinely require them.

### 3. Register the human-facing application

Choose one application type based on the eventual UI:

```text
Separate browser SPA       -> Auth0 Single Page Application, Authorization Code + PKCE
FastAPI/BFF web session    -> Auth0 Regular Web Application, server-held client secret
```

Configure exact development URLs, for example:

```text
Allowed Callback URLs: http://localhost:3000/callback
Allowed Logout URLs:   http://localhost:3000
Allowed Web Origins:   http://localhost:3000
```

Add the equivalent HTTPS production URLs before deployment. Avoid broad wildcard callback origins.
The browser application requests an access token for the Job Notifier API audience and sends it to
FastAPI as `Authorization: Bearer <access-token>`.

### 4. Start invite-only

For the initial private deployment:

1. Enable an Auth0 database connection for the application.
2. Disable public signups on that connection.
3. Create approved users through the Auth0 Dashboard or Management API.
4. Keep unneeded social connections disabled. If social login is enabled, enforce the invitation
   or allow-list policy in a server-side Auth0 Action; hiding a signup button is not authorization.
5. On the first valid API request, create or resolve the corresponding local `users` and
   `user_identities` records transactionally.

When public self-registration is desired, deliberately enable it and add abuse controls, email
verification, rate limiting, and an explicit account-deletion/deactivation workflow.

Auth0 user provisioning documentation:
<https://auth0.com/docs/manage-users/user-accounts/create-users>

### 5. Configure application secrets

Set environment values through Pydantic Settings and the deployment secret manager:

```text
AUTH_REQUIRED=true
AUTH_PROVIDER=auth0
AUTH0_ISSUER=https://YOUR_TENANT_REGION.auth0.com/
AUTH0_AUDIENCE=https://api.job-notifier.example
AUTH0_JWKS_URL=https://YOUR_TENANT_REGION.auth0.com/.well-known/jwks.json
AUTH0_ALGORITHM=RS256
AUTH0_CLIENT_ID=<human-facing application client id>
AUTH0_CLIENT_SECRET=<only for a confidential BFF/web application>
```

The API's ordinary JWT verification does not require the Auth0 client secret. Never place a client
secret in an SPA or commit it to `.env.example`, source control, logs, or traces.

### 6. Verify the integration before exposure

Add automated tests for:

```text
missing token -> 401
expired token -> 401
wrong issuer -> 401
wrong audience -> 401
disallowed algorithm -> 401
valid user token -> principal resolves to internal user_id
inactive local user -> access denied
user A requesting user B resource -> 403 or non-enumerating 404
missing action permission -> 403
admin permission -> allowed only on admin endpoint
service token with runs:dispatch -> dispatch endpoint allowed
human token -> dispatch endpoint denied
JWKS key rotation -> new valid key accepted after refresh
```

Perform one manual smoke test through Auth0 Universal Login, decode only non-sensitive token metadata
for debugging, call `/me`, and confirm that no token, authorization header, email, or secret appears
in logs or LangSmith traces.

Auth0's API token-validation guidance:
<https://auth0.com/docs/secure/tokens/access-tokens/validate-access-tokens>

### 7. Keep weekly cron independent

Deploy Railway cron with the same application image and a worker command, not a stored Auth0 user
session:

```bash
uv run job-notifier dispatch-due
```

Confirm that the worker deployment has database/provider/email secrets but does not need
`AUTH0_CLIENT_ID`, `AUTH0_CLIENT_SECRET`, or a human access token unless it is explicitly calling a
protected HTTP endpoint as a machine-to-machine client.

### 8. Re-check pricing before production

Auth0 plan limits and included features change over time. The initial low-user deployment may fit
the free plan, but verify current monthly-active-user, machine-to-machine, tenant/environment, MFA,
custom-domain, and support limits before production: <https://auth0.com/pricing>.

---

# 67. Data Retention

Implement configurable retention policies.

Suggested initial policy:

```text
canonical job metadata: retain
job observations: retain
evaluations: retain
notifications: retain
search run summaries: retain
raw provider payloads: short retention
raw website HTML: avoid or short retention
resume source: retain only if application requires it
```

Separate source-document retention from normalized profile retention.

---

# 68. Cost Controls

Add explicit safeguards:

```text
max queries/run
max provider results/query
max jobs scored/run
max scoring concurrency
max LLM tokens/call where supported
minimum hard-filtering before LLM scoring
maximum notification count
```

Record token usage per run.

This allows per-user cost reporting later.

---

# 69. Rough Cost Model — Once Per Week

This section is deliberately approximate and should be rechecked against current vendor pricing before production.

Assume:

```text
1 user
4.33 runs/month
8 search queries/run
20–30 jobs scored/run
1 digest email/run
profile/CV not reprocessed unless changed
```

## 69.1 LLM

For an efficient model such as GPT-5.4-mini, assume approximately:

```text
75k–110k input tokens/run
10k–15k output tokens/run
```

At pricing around:

```text
$0.375 / 1M input tokens
$2.25 / 1M output tokens
```

a representative run costs roughly:

```text
$0.05–$0.08
```

Four to five weekly runs per month:

```text
~$0.22–$0.35/user/month
```

Allowing for retries, profile summarization, or larger job descriptions:

```text
budget ~$0.25–$1.00/user/month
```

for LLM usage is a reasonable small-scale planning range.

A much larger reasoning model can cost several times more and is unnecessary for every node.

Recommended approach:

```text
cheap capable model -> query generation
cheap capable model -> job scoring
deterministic Python -> filtering/dedup/ranking
larger model -> only if evaluation proves it materially improves ranking
```

## 69.2 Job search

With:

```text
8 searches/run × 4.33 runs/month
≈ 35 provider searches/user/month
```

a free plan providing 250 searches/month supports roughly:

```text
250 / 35 ≈ 7 users
```

before exceeding the search quota.

Current example:

```text
SerpApi Free: 250 searches/month
SerpApi Starter: $25/month for 1,000 searches
```

At the same weekly pattern, 1,000 searches is enough for roughly:

```text
~28 users
```

before additional capacity is required.

Adzuna also provides a developer API with default usage limits, but its terms and commercial-use conditions must be reviewed before using it as the primary production provider.

For Nigerian coverage, use complementary sources rather than treating one country index as
complete:

| Provider | Best use | Free access | Current paid entry point |
|---|---|---:|---:|
| SerpApi Google Jobs | Nigeria-local aggregation with `location=Nigeria`, `gl=ng` | 250 searches/month | $25/month for 1,000 searches |
| Himalayas JSON API | Remote roles with explicit country/timezone restrictions | Free public API; no key; rate limited | Contact provider for high-volume use |
| Jooble Nigeria REST API | Nigeria-specific Jooble index | 500 requests/key lifetime | Not publicly listed; request terms from Jooble |
| OpenWeb Ninja Remote Jobs | Remote/hybrid roles and geographic eligibility signals | 200 requests/month | $25/month for 10,000 requests |

The recommended implemented complement is SerpApi for local discovery plus Himalayas for
country-eligible/worldwide remote discovery. Provider geography is resolved from each user's
explicit preferences; deployment country/location variables are fallbacks only. Each generated
query still invokes each enabled provider once, so an eight-query weekly run consumes about 35
SerpApi searches per user/month even when several target countries are distributed across the query
set. Keep paid providers behind hard monthly limits and do not enable overlapping Google Jobs
aggregators simultaneously without measuring duplicate rate and marginal recall.

Search-provider cost is likely to become a larger variable cost than the LLM at low frequency.

## 69.3 LangSmith tracing

For a personal/small project:

```text
LangSmith Developer: $0/month
5,000 base traces/month included
```

A weekly job search for a small user base is far below that scale in normal usage.

If you want managed LangSmith Deployment:

```text
LangSmith Plus: $39/seat/month
```

and currently includes one small serverless deployment, with usage terms subject to the platform's current pricing.

Therefore:

```text
Tracing only: potentially $0
Managed deployment + tracing: starts around $39/month
```

## 69.4 Deployment / compute

Railway Hobby currently has:

```text
$5/month minimum usage commitment
```

with the $5 counting toward consumed resources.

For a weekly background process, runtime compute should generally be very small.

Plan on:

```text
~$5/month
```

initially if usage remains below the included amount.

## 69.5 PostgreSQL

For a very small workload:

```text
Neon Free can be sufficient initially
```

or use a low-volume managed PostgreSQL instance.

Budget:

```text
$0–$5/month initially
```

depending on provider and retention.

## 69.6 Email

Resend Free currently includes:

```text
3,000 emails/month
100/day
```

A weekly digest is:

```text
~4.33 emails/user/month
```

Even 100 users would generate only roughly:

```text
433 digest emails/month
```

assuming one email per weekly search.

Expected initial email cost:

```text
$0/month
```

## 69.7 Domain

Optional custom sending domain:

```text
roughly $10–$20/year
```

depending on registrar/TLD.

Not included in monthly platform total below.

## 69.8 Authentication

Auth0 currently provides a free plan suitable for the expected initial user count. The current
published plan includes up to 25,000 monthly active external users, subject to Auth0's feature and
rate limits.

Expected initial authentication cost:

```text
$0/month
```

Recheck pricing before enabling production features such as separate environments, advanced MFA,
higher limits, or expanded machine-to-machine usage.

---

# 70. Estimated Monthly Totals

## Scenario A — One user, lean deployment

```text
Railway Hobby                  ~$5.00
PostgreSQL                     $0–$5
LangSmith Developer            $0
Auth0                          $0
Resend                         $0
Search API                     $0
LLM                            ~$0.25–$1
------------------------------------------------
Estimated                      ~$5.25–$11/month
```

A realistic target for one personal user is therefore around:

```text
~$6/month
```

if free database/search/email tiers remain sufficient.

## Scenario B — Five users, weekly

Approximate:

```text
Railway                        ~$5–$10
Database                       $0–$5
LangSmith Developer            $0
Auth0                          $0
Resend                         $0
Search API                     $0 if <= free quota
LLM                            ~$1.25–$5
------------------------------------------------
Estimated                      ~$6–$20/month
```

Eight queries per weekly run produce approximately 173 searches/month for five users, still below a 250-search free quota.

## Scenario C — Ten users, weekly

Approximate searches:

```text
10 × 8 × 4.33
≈ 346 searches/month
```

This exceeds a 250-search free allowance.

Potential:

```text
Railway                        ~$5–$15
Database                       $0–$10
LangSmith Developer            $0
Auth0                          $0
Resend                         $0
SerpApi Starter                $25
LLM                            ~$2.50–$10
------------------------------------------------
Estimated                      ~$32.50–$60/month
```

## Scenario D — Managed LangSmith deployment

For one/small user count:

```text
LangSmith Plus                 $39
Auth0                          $0 initially
Database                       $0–$5
Search                         $0 initially
LLM                            ~$0.25–$1/user
Email                          $0
Optional separate API hosting  $0–$5+
------------------------------------------------
Estimated                      ~$39–$50+/month
```

The major difference is the fixed managed-platform fee.

---

# 71. Cost Recommendation

For a once-per-week workflow, begin with:

```text
Railway Hobby
+ Railway Cron or dispatcher
+ Neon Free Postgres
+ LangSmith Developer tracing
+ Resend Free
+ free search-provider tier
+ GPT-5.4-mini-class model
```

Expected initial cost:

```text
approximately $5–$10/month
```

for a personal/small deployment.

Do not pay $39/month for managed LangSmith Deployment until its operational convenience is worth more to you than the difference in platform cost.

Move to LangSmith Plus/managed deployment when you value:

```text
managed graph hosting
managed cron
reduced infrastructure maintenance
team access
higher operational convenience
```

Use paid search before upgrading the LLM if job coverage is the limiting factor.

For this application, **search coverage/quality is likely to become the meaningful spend before LLM inference does**.

---

# 72. Scaling Cost Formula

For rough forecasting:

```text
monthly_runs
    = users × runs_per_user_per_month

search_calls
    = monthly_runs × queries_per_run

LLM_cost
    = monthly_runs × average_LLM_cost_per_run

emails
    = monthly_runs × notifications_per_run
```

At weekly frequency:

```text
runs_per_user_per_month ≈ 4.33
```

With 8 queries/run:

```text
search_calls/user/month ≈ 34.6
```

With ~$0.05–$0.20 LLM cost/run:

```text
LLM/user/month ≈ $0.22–$0.87
```

This makes it straightforward to estimate future user counts.

---

# 73. Implementation Phases for Codex

Do not implement everything in one enormous commit.

## Phase 1 — Foundation

Build:

```text
pyproject.toml
uv
Ruff
ty
settings
domain models
database connection
Alembic
repository abstractions
structured logging
tests
```

Acceptance:

```bash
make check
```

passes.

## Phase 2 — Personalization

Build:

```text
user model
resume ingestion
website ingestion
manual preferences
profile extraction
profile merge rules
profile versioning
```

Acceptance:

Given a CV and/or website plus manual preferences, generate a valid versioned `CandidateProfile`.

## Phase 3 — Search

Build:

```text
JobSearchProvider protocol
provider registry
one working provider
normalization
canonical URL logic
fingerprinting
deduplication
provider contract tests
```

## Phase 4 — Filtering and Scoring

Build:

```text
hard filters
structured LLM scorer
scoring policy configuration
ranking
prompt versioning
golden tests
```

## Phase 5 — Persistence History

Build:

```text
search_runs
search_queries
search_provider_runs
job_observations
filter_results
job_evaluations
notifications
```

## Phase 6 — LangGraph

Build:

```text
load_profile
generate_queries
search
normalize
deduplicate
filter
score
rank/select
persist
notify
finalize
```

Add graph routing tests.

## Phase 7 — LangSmith

Instrument:

```text
graph root run
LLM calls
search providers
profile extraction
website fetch
notification send
```

Add metadata correlation.

Trace inputs and outputs must use explicit privacy projections. With safe payload visibility
enabled, website ingestion traces may include the canonical source URL only after credentials,
query parameters, and fragments have been removed, along with bounded status/count/version data
and controlled error reasons. Never export fetched page text, CV content, LLM prompts/responses,
job descriptions, or unmarked graph state. Provider traces must expose controlled timeout,
request, and response error classifications. `LANGSMITH_INCLUDE_SEARCH_CONTENT=true` may opt the
deployment into tracing generated search terms and bounded job summaries containing title,
company, location, source, and sanitized URL; raw payloads and descriptions remain excluded.
Operators may still fully suppress projected inputs or outputs through the LangSmith hide settings.

## Phase 8 — Scheduling

Build:

```text
schedule CRUD
timezone handling
next_run_at
dispatcher
manual run
multiple schedules/user
Railway cron integration
optional LangSmith cron adapter
worker dispatch without human access tokens
```

## Phase 9 — FastAPI

Expose:

```text
Auth0 access-token verification
external identity -> internal user_id mapping
authenticated principal dependency
owner/admin authorization
invite-only onboarding support
profile management
preferences
schedule management
manual run
job history
run history
optional machine-to-machine dispatch endpoint
```

Acceptance:

Human management endpoints fail closed without a valid API access token, cross-user access is
denied, `/me` routes resolve the internal user from `(issuer, subject)`, and scheduled worker runs
continue without storing or refreshing a human Auth0 token.

## Phase 10 — Production

Add:

```text
Docker
CI/CD
production migrations
health endpoints
secret management
deployment docs
cost guards
monitoring
```

## Phase 11 — Job Digest Email

Build:

```text
validated per-user notification_email search preference
dedicated search_preferences.notification_email column
escaped ranked HTML digest with canonical job links
Resend HTTP adapter with explicit timeout and bounded response size
bounded retries for timeouts, transport failures, HTTP 429, and HTTP 5xx
stable provider idempotency header
persist-before-send notification coordinator
atomic pending/failed -> sending claim
sent provider message ID and typed failed delivery state
automatic API, manual-run, and scheduled-worker composition
Railway email configuration and setup documentation
```

Acceptance:

```text
PUT /me/preferences accepts and normalizes notification_email.
A run with selected jobs and a configured destination sends one ranked digest through Resend.
Retrying or concurrently dispatching the same search_run_id does not send a second digest.
Provider failures are persisted, remain retryable, and finalize the graph as partial_success.
A missing per-user destination performs no provider call and finalizes as partial_success.
Email addresses, API keys, provider response bodies, and job descriptions are absent from logs and traces.
```

## Phase 12 — Nigerian and Geographic Eligibility Coverage

Build:

```text
SerpApi Google Jobs adapter localized to Nigeria
Himalayas remote-jobs adapter with country eligibility restrictions
provider-specific enablement, limits, priorities, timeouts, and response bounds
residence, preferred-country, work-authorization, relocation, and sponsorship preferences
normalized remote eligibility and sponsorship evidence on canonical jobs
deterministic rejection of definite geographic/work-authorization incompatibilities
provider attribution in job digest email
Railway and local provider configuration documentation
```

Acceptance:

```text
SerpApi queries use engine=google_jobs, gl=ng, and a Nigeria location by default.
Himalayas queries include Nigeria-eligible and worldwide remote roles.
A remote role restricted to countries excluding NG is rejected for a user working from NG.
A worldwide remote role remains eligible for a user working from NG.
Unknown eligibility never causes a hard rejection.
An explicitly no-sponsorship role is rejected when sponsorship is required.
Job eligibility evidence survives persistence and provider failures remain isolated.
```

## Phase 13 — Per-user Provider Geography

Build:

```text
provider-specific per-request country/location targets
SerpApi targeting from preferred countries and locations
Himalayas targeting from remote-work countries
residence-country fallback before deployment configuration
deterministic multi-country distribution across bounded queries
provider registration countries retained as final fallbacks
```

Acceptance:

```text
Two users with different geographic preferences produce different provider request parameters.
SerpApi uses preferred_countries and preferred_locations, then residence_country.
Himalayas uses remote_work_countries, then residence_country.
Profiles with no geographic preference continue using Railway/environment defaults.
Multiple countries do not multiply provider invocations beyond the existing query bound.
CV and website locations never become search geography without explicit user preferences.
```

## Phase 14 — Jooble Nigeria Search

Build:

```text
regional Jooble POST adapter using the target job title and resolved local location
typed Jooble request configuration and startup credential validation
one-page result and streamed response-size bounds with no automatic retry
per-user Jooble country/location targets derived from explicit search preferences
regional-market guard that avoids spending Nigeria-key credits on another country
validated per-listing normalization with stable IDs, salary parsing, and attribution
privacy-safe provider input, output, and error tracing in LangSmith
Railway and local configuration plus free-key quota documentation
```

Acceptance:

```text
Jooble is disabled by default and JOOBLE_API_KEY is required when enabled.
Nigeria searches POST target_title as keywords and the resolved location to ng.jooble.org.
Each generated query consumes at most one Jooble request and returns a bounded first page.
Requests targeted outside the configured regional market make no Jooble API call.
Malformed responses and upstream failures are isolated as typed provider outcomes.
Incomplete listings do not discard other valid jobs in the same response.
Jooble IDs, source attribution, and unambiguous annual salary data reach RawJob.
API keys, provider bodies, and job descriptions do not appear in traces or controlled errors.
```

## Phase 15 — Search Preference Management

Build:

```text
owner-scoped GET /me/preferences retrieval using the latest profile aggregate
full-document PUT /me/preferences replacement with existing validation
field-level PATCH /me/preferences merge semantics
explicit clearing of collection and nullable preference fields
independent profile:read and profile:write authorization
strict rejection of unknown fields, empty patches, invalid nulls, and invalid merged documents
API usage and replacement-versus-merge documentation
```

Acceptance:

```text
GET returns the caller's stored preferences or validated defaults when none have been stored.
PUT replaces the full preferences document and defaults omitted fields.
PATCH changes only explicitly supplied fields and preserves every omitted field.
An empty list clears a list preference and null clears only a nullable preference.
Empty patches, non-nullable nulls, and invalid salary/currency combinations return 422.
Missing profiles and cross-owner access do not disclose another user's preferences.
GET requires profile:read; PUT and PATCH require profile:write.
```

---

# 74. Codex Working Rules

Codex must:

1. Work phase by phase.
2. Keep the application runnable after every phase.
3. Run formatting before declaring a phase complete.
4. Run linting before declaring a phase complete.
5. Run type checking before declaring a phase complete.
6. Run unit tests before declaring a phase complete.
7. Add tests with each business feature.
8. Do not leave obvious TODOs for required behavior.
9. Do not suppress type errors simply to pass CI.
10. Do not globally disable Ruff rules to silence isolated problems.
11. Do not replace architecture with monolithic utility files.
12. Do not put SQL directly into graph nodes.
13. Do not instantiate HTTP/LLM clients directly throughout the graph.
14. Do not use mutable global application state.
15. Do not duplicate domain models as unrelated dictionaries.
16. Keep prompts versioned.
17. Keep migrations in source control.
18. Document architectural deviations from this specification.

At the end of each phase, Codex should report:

```text
files created/changed
important design decisions
tests added
commands run
results
remaining work for next phase
```

---

# 75. Definition of Done

The application is not complete until:

- [ ] Multiple users are supported.
- [ ] External identities map to internal UUID users by `(provider, issuer, subject)`.
- [ ] Public management endpoints require a validated access token.
- [ ] JWT signature, issuer, audience, expiry, not-before, and algorithm are validated.
- [ ] Ordinary users cannot access another user's resources.
- [ ] Scheduled execution does not depend on a human Auth0 session or stored access token.
- [ ] Authentication can be disabled only when no public management API is exposed.
- [ ] Each user has independent profile data.
- [ ] Resume ingestion works.
- [ ] Personal website ingestion works.
- [ ] Manual preferences override inference appropriately.
- [ ] Profiles are versioned.
- [ ] Multiple schedules per user are supported.
- [ ] IANA timezones are supported.
- [ ] One reusable LangGraph serves all users.
- [ ] Search providers are pluggable.
- [ ] Search results normalize into one canonical model.
- [ ] Historical duplicates are identified.
- [ ] Discovery observations are retained.
- [ ] Deterministic hard filtering occurs before LLM scoring.
- [ ] Every filter rejection stores its reason.
- [ ] LLM scoring uses Pydantic structured output.
- [ ] Job scoring uses bounded concurrency.
- [ ] Ranking is deterministic after scoring.
- [ ] Job history is stored in PostgreSQL.
- [ ] Every discovered job can be traced to run/query/provider.
- [ ] Historical evaluations are preserved.
- [ ] Notifications are idempotent.
- [ ] LangSmith traces graph execution.
- [ ] LangSmith traces correlate with `search_run_id`.
- [ ] Prompt/model/profile/scoring versions are stored.
- [ ] Provider partial failures are tolerated.
- [ ] Network calls use explicit timeouts.
- [ ] Retry behavior is bounded.
- [ ] Configuration uses Pydantic Settings.
- [ ] Production Python has proper typing.
- [ ] Ruff lint passes.
- [ ] Ruff format check passes.
- [ ] ty passes.
- [ ] pytest passes.
- [ ] Alembic migrations work.
- [ ] Docker build passes.
- [ ] CI gates deployment.
- [ ] README documents local setup.
- [ ] README documents production deployment.
- [ ] README documents adding a search provider.
- [ ] README documents adding a notification provider.
- [ ] Cost controls are configurable.
- [ ] LLM token usage is observable.
- [ ] Manual `Run now` uses the same workflow as scheduled runs.

---

# 76. Final Architectural Summary

Use:

```text
                       USER DATA
                          │
        ┌─────────────────┼─────────────────┐
        │                 │                 │
       CV              Website         Preferences
        │                 │                 │
        └─────────────────┼─────────────────┘
                          ▼
                 Versioned Profile
                          │
                          ▼
                     PostgreSQL
                          ▲
                          │
Scheduler ─────────► LangGraph ◄──────── Manual Run
                          │
         ┌────────────────┼────────────────┐
         │                │                │
      Search             LLM            Email
    Providers          Scoring        Notification
         │                │                │
         └────────────────┼────────────────┘
                          │
                          ▼
                       Results
                          │
             ┌────────────┼─────────────┐
             ▼            ▼             ▼
         PostgreSQL   LangSmith       Logs
         history      AI tracing    operations
```

**PostgreSQL answers:** What jobs did we find, score, reject, and notify?

**LangSmith answers:** How did the graph/LLM arrive at the result?

**Logs answer:** Did the application and infrastructure operate correctly?

That separation should be maintained throughout the implementation.

---

# 77. Pricing References Checked August 30, 2026

Pricing is time-sensitive. Recheck before purchasing services.

- LangSmith pricing: https://www.langchain.com/pricing
- Railway pricing: https://railway.com/pricing
- Railway cron documentation: https://docs.railway.com/cron-jobs
- OpenAI API pricing: https://platform.openai.com/pricing
- SerpApi pricing: https://serpapi.com/pricing
- SerpApi Google Jobs API: https://serpapi.com/google-jobs-api
- Himalayas remote jobs API: https://himalayas.app/docs/remote-jobs-api
- Jooble Nigeria REST API registration: https://ng.jooble.org/api/about
- Jooble REST API documentation: https://help.jooble.org/en/support/solutions/articles/60001448238-rest-api-documentation
- OpenWeb Ninja Remote Jobs pricing: https://www.openwebninja.com/api/remote-jobs
- SearchAPI pricing: https://www.searchapi.io/pricing
- Adzuna API overview: https://developer.adzuna.com/overview
- Adzuna API terms / default limits: https://developer.adzuna.com/docs/terms_of_service
- Resend pricing: https://resend.com/pricing
- Neon pricing information: https://neon.com/pricing
- Auth0 pricing: https://auth0.com/pricing
- Auth0 FastAPI API quickstart: https://auth0.com/docs/quickstart/backend/fastapi
- Auth0 access-token validation: https://auth0.com/docs/secure/tokens/access-tokens/validate-access-tokens
- Auth0 user provisioning: https://auth0.com/docs/manage-users/user-accounts/create-users

---

## Recommended first deployment

For this project's current expected usage—approximately one run per week—start lean:

```text
Railway Hobby
Railway Cron / scheduler dispatcher
Neon Free PostgreSQL
LangSmith Developer tracing
Resend Free
free job-search API tier
small capable OpenAI model
Auth0 deferred until a management API is exposed, then Auth0 Free initially
```

Target initial operating cost:

```text
approximately $5–$10/month for a personal/small deployment
```

Then scale individual components only when actual usage metrics justify it.
