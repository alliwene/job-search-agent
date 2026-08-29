"""Application-level values for search execution and deduplication."""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from job_notifier.domain.models import JobPosting


class ProviderSearchStatus(StrEnum):
    """Outcome of one provider invocation."""

    SUCCESS = "success"
    FAILED = "failed"


class DuplicateReason(StrEnum):
    """Deterministic evidence used to identify the same job posting."""

    PROVIDER_EXTERNAL_ID = "provider_external_id"
    CANONICAL_URL = "canonical_url"
    CONTENT_SIGNATURE = "content_signature"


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
class DuplicateMatch:
    """A duplicate listing mapped to its retained canonical job."""

    duplicate_job: JobPosting
    canonical_job_id: UUID
    reason: DuplicateReason
    matched_historical: bool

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
