"""Run-scoped domain artifacts kept out of serialized LangGraph state."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from job_notifier.domain.jobs import (
    JobPosting,
    RawJob,
    SearchPreferences,
    SearchQuery,
)
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.domain.runs import SearchRun
from job_notifier.scoring.models import (
    FilterDecision,
    ScoredJob,
    ScoringFailure,
)
from job_notifier.search.models import (
    DeduplicationResult,
    NormalizationFailure,
    ProviderSearchOutcome,
)


@dataclass(frozen=True, slots=True)
class QuerySearchArtifacts:
    """Raw provider evidence and timing for one generated query."""

    query: SearchQuery
    jobs: tuple[RawJob, ...]
    provider_outcomes: tuple[ProviderSearchOutcome, ...]
    started_at: datetime


@dataclass(frozen=True, slots=True)
class NormalizedJobOccurrence:
    """One normalized listing together with the query that discovered it."""

    query_id: UUID
    job: JobPosting


@dataclass(slots=True)
class RunArtifacts:
    """Full transient values addressed by the small graph-state references."""

    profile: CandidateProfile | None = None
    preferences: SearchPreferences | None = None
    historical_jobs: tuple[JobPosting, ...] = ()
    queries: tuple[SearchQuery, ...] = ()
    queries_created_at: datetime | None = None
    query_searches: tuple[QuerySearchArtifacts, ...] = ()
    normalized_job_occurrences: tuple[NormalizedJobOccurrence, ...] = ()
    normalization_failures: tuple[NormalizationFailure, ...] = ()
    deduplication: DeduplicationResult | None = None
    filter_decisions: tuple[FilterDecision, ...] = ()
    scored_jobs: tuple[ScoredJob, ...] = ()
    scoring_failures: tuple[ScoringFailure, ...] = ()
    ranked_jobs: tuple[ScoredJob, ...] = ()
    selected_jobs: tuple[ScoredJob, ...] = ()
    partial_failure_codes: list[str] = field(default_factory=list)
    run: SearchRun | None = None
    persisted: bool = False
    notification_ids: tuple[UUID, ...] = ()
    notifications_sent: int = 0

    @property
    def normalized_jobs(self) -> tuple[JobPosting, ...]:
        """Return normalized jobs in discovery-occurrence order."""
        return tuple(occurrence.job for occurrence in self.normalized_job_occurrences)

    def require_profile(self) -> tuple[CandidateProfile, SearchPreferences]:
        """Return loaded profile data or fail on an invalid graph transition."""
        if self.profile is None or self.preferences is None:
            raise RuntimeError("profile artifacts are unavailable")
        return self.profile, self.preferences

    def require_deduplication(self) -> DeduplicationResult:
        """Return deduplicated jobs or fail on an invalid graph transition."""
        if self.deduplication is None:
            raise RuntimeError("deduplication artifacts are unavailable")
        return self.deduplication

    def add_partial_failure(self, code: str) -> None:
        """Record a stable partial-failure code once, preserving discovery order."""
        if code not in self.partial_failure_codes:
            self.partial_failure_codes.append(code)
