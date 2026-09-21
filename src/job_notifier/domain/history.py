"""Infrastructure-independent values for complete search-run business history."""

from datetime import datetime
from itertools import pairwise
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from job_notifier.domain.base import DomainModel
from job_notifier.domain.enums import DuplicateReason, ProviderSearchStatus
from job_notifier.domain.jobs import (
    JobPosting,
    SearchQuery,
)
from job_notifier.domain.notifications import Notification
from job_notifier.domain.runs import SearchRun
from job_notifier.domain.scoring import FilterResult, JobMatchScore


def _require_aware(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone")
    return value


class SearchQueryRecord(DomainModel):
    """One query attached to its owning search run."""

    user_id: UUID
    search_run_id: UUID
    query: SearchQuery
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def validate_created_at(cls, value: datetime) -> datetime:
        return _require_aware(value, "created_at")


class SearchProviderRun(DomainModel):
    """Recorded outcome of one provider invocation for one query."""

    id: UUID
    user_id: UUID
    search_run_id: UUID
    search_query_id: UUID
    provider: str = Field(min_length=1, max_length=100)
    status: ProviderSearchStatus
    jobs_received: int = Field(default=0, ge=0)
    duration_ms: int = Field(ge=0)
    started_at: datetime
    completed_at: datetime
    error_code: str | None = Field(default=None, max_length=100)

    @field_validator("started_at", "completed_at")
    @classmethod
    def validate_timestamps(cls, value: datetime, info: object) -> datetime:
        return _require_aware(value, getattr(info, "field_name", "timestamp"))

    @field_validator("provider")
    @classmethod
    def normalize_provider(cls, value: str) -> str:
        return value.casefold()

    @model_validator(mode="after")
    def validate_outcome(self) -> "SearchProviderRun":
        if self.completed_at < self.started_at:
            raise ValueError("completed_at cannot be earlier than started_at")
        if self.status is ProviderSearchStatus.FAILED and not self.error_code:
            raise ValueError("error_code is required for a failed provider run")
        if self.status is ProviderSearchStatus.SUCCESS and self.error_code:
            raise ValueError("a successful provider run cannot include an error_code")
        return self


class JobObservation(DomainModel):
    """Immutable provider discovery evidence mapped to one canonical job."""

    id: UUID
    user_id: UUID
    search_run_id: UUID
    search_query_id: UUID
    provider_run_id: UUID
    job_id: UUID
    observed_job: JobPosting
    observed_at: datetime
    duplicate_reason: DuplicateReason | None = None
    matched_historical: bool = False

    @field_validator("observed_at")
    @classmethod
    def validate_observed_at(cls, value: datetime) -> datetime:
        return _require_aware(value, "observed_at")

    @model_validator(mode="after")
    def validate_duplicate_evidence(self) -> "JobObservation":
        if self.matched_historical and self.duplicate_reason is None:
            raise ValueError("a historical duplicate observation requires duplicate_reason")
        if self.job_id != self.observed_job.id and self.duplicate_reason is None:
            raise ValueError("an observation mapped to another job requires duplicate_reason")
        return self


class JobFilterRecord(DomainModel):
    """One deterministic filter decision attached to a search run and job."""

    id: UUID
    user_id: UUID
    search_run_id: UUID
    job_id: UUID
    result: FilterResult
    filtered_at: datetime

    @field_validator("filtered_at")
    @classmethod
    def validate_filtered_at(cls, value: datetime) -> datetime:
        return _require_aware(value, "filtered_at")


class JobEvaluation(DomainModel):
    """Append-only semantic evaluation against an exact profile version."""

    id: UUID
    user_id: UUID
    search_run_id: UUID
    profile_id: UUID
    profile_version: int = Field(ge=1)
    job_id: UUID
    score: JobMatchScore
    rank: int = Field(ge=1)
    selected: bool = False
    evaluated_at: datetime

    @field_validator("evaluated_at")
    @classmethod
    def validate_evaluated_at(cls, value: datetime) -> datetime:
        return _require_aware(value, "evaluated_at")


class SearchHistory(DomainModel):
    """One transaction-ready aggregate of a search run's business history."""

    run: SearchRun
    queries: tuple[SearchQueryRecord, ...] = ()
    provider_runs: tuple[SearchProviderRun, ...] = ()
    canonical_jobs: tuple[JobPosting, ...] = ()
    observations: tuple[JobObservation, ...] = ()
    filter_results: tuple[JobFilterRecord, ...] = ()
    evaluations: tuple[JobEvaluation, ...] = ()
    notifications: tuple[Notification, ...] = ()

    @model_validator(mode="after")
    def validate_references(self) -> "SearchHistory":
        user_id = self.run.user_id
        run_id = self.run.id
        query_ids = {record.query.query_id for record in self.queries}
        provider_runs = {record.id: record for record in self.provider_runs}
        canonical_job_ids = {job.id for job in self.canonical_jobs}
        observed_job_ids = {record.job_id for record in self.observations}
        filter_job_ids = {record.job_id for record in self.filter_results}
        accepted_job_ids = {
            record.job_id for record in self.filter_results if record.result.accepted
        }

        _require_unique(query_ids, len(self.queries), "search query IDs")
        _require_unique(set(provider_runs), len(self.provider_runs), "provider run IDs")
        _require_unique(
            {(record.search_query_id, record.provider.casefold()) for record in self.provider_runs},
            len(self.provider_runs),
            "query/provider pairs",
        )
        _require_unique(canonical_job_ids, len(self.canonical_jobs), "canonical job IDs")
        _require_unique(
            {job.canonical_key for job in self.canonical_jobs},
            len(self.canonical_jobs),
            "canonical job keys",
        )
        _require_unique(
            {record.id for record in self.observations},
            len(self.observations),
            "observation IDs",
        )
        _require_unique(
            {record.id for record in self.filter_results},
            len(self.filter_results),
            "filter result IDs",
        )
        _require_unique(filter_job_ids, len(self.filter_results), "filtered job IDs")
        _require_unique(
            {record.id for record in self.evaluations},
            len(self.evaluations),
            "evaluation IDs",
        )
        _require_unique(
            {record.job_id for record in self.evaluations},
            len(self.evaluations),
            "evaluated job IDs",
        )
        _require_unique(
            {record.rank for record in self.evaluations},
            len(self.evaluations),
            "evaluation ranks",
        )
        _require_unique(
            {notification.id for notification in self.notifications},
            len(self.notifications),
            "notification IDs",
        )
        _require_unique(
            {notification.idempotency_key for notification in self.notifications},
            len(self.notifications),
            "notification idempotency keys",
        )

        for record in self.queries:
            _require_owner(record.user_id, record.search_run_id, user_id, run_id)
        for record in self.provider_runs:
            _require_owner(record.user_id, record.search_run_id, user_id, run_id)
            if record.search_query_id not in query_ids:
                raise ValueError("provider run references a query outside this history")
        for record in self.observations:
            _require_owner(record.user_id, record.search_run_id, user_id, run_id)
            provider_run = provider_runs.get(record.provider_run_id)
            if provider_run is None or provider_run.search_query_id != record.search_query_id:
                raise ValueError("observation references an inconsistent provider run")
            if provider_run.provider != record.observed_job.source:
                raise ValueError("observation provider must match its provider run")
            if not record.matched_historical and record.job_id not in canonical_job_ids:
                raise ValueError("a new observation requires its canonical job in this history")
        for record in self.filter_results:
            _require_owner(record.user_id, record.search_run_id, user_id, run_id)
            if record.job_id not in observed_job_ids:
                raise ValueError("filter result references a job not observed in this run")
        for record in self.evaluations:
            _require_owner(record.user_id, record.search_run_id, user_id, run_id)
            if (
                record.profile_id != self.run.profile_id
                or record.profile_version != self.run.profile_version
            ):
                raise ValueError("evaluation profile version must match the search run")
            if record.job_id not in accepted_job_ids:
                raise ValueError("evaluation requires an accepted filter result")
        for notification in self.notifications:
            _require_owner(notification.user_id, notification.search_run_id, user_id, run_id)
        if self.run.queries_generated != len(self.queries):
            raise ValueError("run query count must match query history")
        if filter_job_ids != canonical_job_ids:
            raise ValueError("every current canonical job requires one filter result")
        ranks = {record.rank for record in self.evaluations}
        if ranks != set(range(1, len(self.evaluations) + 1)):
            raise ValueError("evaluation ranks must be contiguous from one")
        ranked_evaluations = sorted(self.evaluations, key=lambda record: record.rank)
        if any(
            earlier.score.total_score < later.score.total_score
            for earlier, later in pairwise(ranked_evaluations)
        ):
            raise ValueError("evaluation ranks must follow descending total score")
        selected_ranks = {record.rank for record in self.evaluations if record.selected}
        if selected_ranks != set(range(1, len(selected_ranks) + 1)):
            raise ValueError("selected evaluations must form the leading rank prefix")
        if self.run.jobs_received != sum(record.jobs_received for record in self.provider_runs):
            raise ValueError("run received-job count must match provider history")
        if self.run.jobs_normalized != len(self.observations):
            raise ValueError("run normalized-job count must match observation history")
        if self.run.jobs_duplicate != sum(
            record.duplicate_reason is not None for record in self.observations
        ):
            raise ValueError("run duplicate-job count must match observation history")
        if self.run.jobs_filtered_out != sum(
            not record.result.accepted for record in self.filter_results
        ):
            raise ValueError("run filtered-job count must match filter history")
        if self.run.jobs_scored != len(self.evaluations):
            raise ValueError("run scored-job count must match evaluation history")
        if self.run.jobs_selected != sum(record.selected for record in self.evaluations):
            raise ValueError("run selected-job count must match evaluation history")
        return self


def _require_owner(
    actual_user_id: UUID,
    actual_run_id: UUID,
    expected_user_id: UUID,
    expected_run_id: UUID,
) -> None:
    if actual_user_id != expected_user_id or actual_run_id != expected_run_id:
        raise ValueError("history records must belong to the search run owner")


def _require_unique(
    values: set[UUID] | set[int] | set[str] | set[tuple[UUID, str]],
    expected_count: int,
    label: str,
) -> None:
    if len(values) != expected_count:
        raise ValueError(f"{label} must be unique within a search history")
