"""Application-level values for search execution and deduplication."""

from dataclasses import dataclass
from uuid import UUID

from job_notifier.domain.enums import DuplicateReason, ProviderSearchStatus
from job_notifier.domain.jobs import (
    JobPosting,
    RawJob,
)


@dataclass(frozen=True, slots=True)
class ProviderSearchOutcome:
    """Operational result of one isolated provider call."""

    provider: str
    status: ProviderSearchStatus
    jobs_received: int
    duration_ms: int
    error_code: str | None = None


@dataclass(frozen=True, slots=True)
class NormalizationFailure:
    """A provider listing that could not enter the canonical job model."""

    provider: str
    external_id: str | None
    error_code: str


@dataclass(frozen=True, slots=True)
class RawSearchResult:
    """Provider listings and outcomes before canonical normalization."""

    jobs: tuple[RawJob, ...]
    provider_outcomes: tuple[ProviderSearchOutcome, ...]

    @property
    def raw_jobs_received(self) -> int:
        """Return the provider-reported number of accepted raw listings."""
        return sum(outcome.jobs_received for outcome in self.provider_outcomes)


@dataclass(frozen=True, slots=True)
class NormalizedJobsResult:
    """Canonical listings and isolated failures before deduplication."""

    jobs: tuple[JobPosting, ...]
    failures: tuple[NormalizationFailure, ...]


@dataclass(frozen=True, slots=True)
class DuplicateMatch:
    """A duplicate listing mapped to its retained canonical job."""

    occurrence_index: int
    duplicate_job: JobPosting
    canonical_job_id: UUID
    reason: DuplicateReason
    matched_historical: bool

    def __post_init__(self) -> None:
        if self.occurrence_index < 0:
            raise ValueError("occurrence_index cannot be negative")

    @property
    def duplicate_job_id(self) -> UUID:
        """Return the duplicate listing identity while retaining its observation metadata."""
        return self.duplicate_job.id


@dataclass(frozen=True, slots=True)
class DeduplicationResult:
    """Unique current-run jobs and every duplicate decision."""

    jobs: tuple[JobPosting, ...]
    duplicates: tuple[DuplicateMatch, ...]


@dataclass(frozen=True, slots=True)
class JobSearchResult:
    """Normalized, deduplicated output from all enabled providers."""

    jobs: tuple[JobPosting, ...]
    duplicates: tuple[DuplicateMatch, ...]
    provider_outcomes: tuple[ProviderSearchOutcome, ...]
    normalization_failures: tuple[NormalizationFailure, ...]
    raw_jobs_received: int

    @property
    def partial_success(self) -> bool:
        """Return whether at least one provider succeeded and another failed."""
        statuses = {outcome.status for outcome in self.provider_outcomes}
        return statuses == {ProviderSearchStatus.SUCCESS, ProviderSearchStatus.FAILED}
