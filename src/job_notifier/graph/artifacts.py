"""Run-scoped domain artifacts kept out of serialized LangGraph state."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from job_notifier.domain.models import (
    CandidateProfile,
    JobPosting,
    RawJob,
    SearchPreferences,
    SearchQuery,
    SearchRun,
)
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


@dataclass(slots=True)
class RunArtifacts:
    """Full transient values addressed by the small graph-state references."""

    profile: CandidateProfile | None = None
    preferences: SearchPreferences | None = None
    historical_jobs: tuple[JobPosting, ...] = ()
    queries: tuple[SearchQuery, ...] = ()
    queries_created_at: datetime | None = None
    query_searches: tuple[QuerySearchArtifacts, ...] = ()
    normalized_jobs: tuple[JobPosting, ...] = ()
    normalization_failures: tuple[NormalizationFailure, ...] = ()
    job_query_ids: dict[UUID, UUID] = field(default_factory=dict)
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
