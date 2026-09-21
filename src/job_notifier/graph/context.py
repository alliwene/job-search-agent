"""Immutable per-invocation context and application-service contracts."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from job_notifier.constants import CONFIGURATION_VERSION, GRAPH_VERSION
from job_notifier.domain.enums import TriggerType
from job_notifier.domain.history import SearchHistory
from job_notifier.domain.jobs import (
    JobPosting,
    JobSearchRequest,
    RawJob,
    SearchPreferences,
    SearchQuery,
)
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.domain.runs import SearchRun
from job_notifier.scoring.models import (
    FilterDecision,
    RankedSelectionResult,
    ScoredJob,
    ScoringBatchResult,
)
from job_notifier.search.models import DeduplicationResult, NormalizedJobsResult, RawSearchResult

from .artifacts import RunArtifacts

Clock = Callable[[], datetime]
UuidFactory = Callable[[], UUID]


@dataclass(frozen=True, slots=True)
class ProfileSnapshot:
    """Current profile data plus bounded canonical history for one user."""

    profile: CandidateProfile
    preferences: SearchPreferences
    historical_jobs: tuple[JobPosting, ...] = ()


@dataclass(frozen=True, slots=True)
class NotificationDispatch:
    """Idempotency-aware notification outcome returned to graph orchestration."""

    notification_ids: tuple[UUID, ...] = ()
    sent_count: int = 0
    already_sent: bool = False

    def __post_init__(self) -> None:
        if self.sent_count < 0 or self.sent_count > len(self.notification_ids):
            raise ValueError("sent_count must fit within notification_ids")


class ProfileLoader(Protocol):
    async def load(self, *, user_id: UUID) -> ProfileSnapshot: ...


class SearchQueryGenerator(Protocol):
    async def generate(
        self,
        *,
        profile: CandidateProfile,
        preferences: SearchPreferences,
        max_queries: int,
    ) -> tuple[SearchQuery, ...]: ...


class SearchWorkflowService(Protocol):
    async def search_sources(self, request: JobSearchRequest) -> RawSearchResult: ...

    def normalize_jobs(self, raw_jobs: Sequence[RawJob]) -> NormalizedJobsResult: ...

    def deduplicate_jobs(
        self,
        jobs: Sequence[JobPosting],
        *,
        historical_jobs: Sequence[JobPosting] = (),
    ) -> DeduplicationResult: ...


class ScoringWorkflowService(Protocol):
    def hard_filter(
        self,
        *,
        jobs: Sequence[JobPosting],
        preferences: SearchPreferences,
    ) -> tuple[FilterDecision, ...]: ...

    async def score_jobs(
        self,
        *,
        filter_decisions: Sequence[FilterDecision],
        profile: CandidateProfile,
        preferences: SearchPreferences,
    ) -> ScoringBatchResult: ...

    def rank_and_select(
        self,
        *,
        scored_jobs: Sequence[ScoredJob],
        preferences: SearchPreferences,
    ) -> RankedSelectionResult: ...


class SearchHistoryStore(Protocol):
    async def persist(self, history: SearchHistory) -> None: ...

    async def update_run(self, run: SearchRun) -> SearchRun: ...


class NotificationCoordinator(Protocol):
    async def notify(
        self,
        *,
        user_id: UUID,
        search_run_id: UUID,
        selected_jobs: Sequence[ScoredJob],
    ) -> NotificationDispatch: ...


@dataclass(frozen=True, slots=True)
class ServiceContainer:
    """Application services shared by all nodes in one graph invocation."""

    profiles: ProfileLoader
    query_generator: SearchQueryGenerator
    search: SearchWorkflowService
    scoring: ScoringWorkflowService
    history: SearchHistoryStore
    notifications: NotificationCoordinator | None = None


@dataclass(frozen=True, slots=True)
class RunContext:
    """Typed runtime context for one user execution of the reusable graph."""

    user_id: UUID
    search_run_id: UUID
    schedule_id: UUID | None
    trigger_type: TriggerType
    services: ServiceContainer
    artifacts: RunArtifacts = field(default_factory=RunArtifacts)
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    max_queries: int = 8
    max_results_per_query: int = 50
    country: str | None = None
    graph_version: str = GRAPH_VERSION
    configuration_version: str = CONFIGURATION_VERSION
    environment: str = "development"
    langsmith_trace_id: UUID | None = None
    clock: Clock = field(default=lambda: datetime.now(UTC), repr=False, compare=False)
    uuid_factory: UuidFactory = field(default=uuid4, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.started_at.tzinfo is None or self.started_at.utcoffset() is None:
            raise ValueError("started_at must include a timezone")
        if not 1 <= self.max_queries <= 50:
            raise ValueError("max_queries must be between 1 and 50")
        if not 1 <= self.max_results_per_query <= 500:
            raise ValueError("max_results_per_query must be between 1 and 500")
        if self.country is not None and (len(self.country) != 2 or not self.country.isalpha()):
            raise ValueError("country must be a two-letter country code")
        if self.langsmith_trace_id is not None and self.langsmith_trace_id != self.search_run_id:
            raise ValueError("langsmith_trace_id must equal search_run_id for root correlation")
