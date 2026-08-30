"""Domain enumerations shared across application layers."""

from enum import StrEnum


class WorkArrangement(StrEnum):
    """Where a role is expected to be performed."""

    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"


class LocationPolicy(StrEnum):
    """Whether preferred countries influence ranking or are mandatory."""

    PREFER = "prefer"
    REQUIRE = "require"


class RemoteEligibilityScope(StrEnum):
    """How precisely a remote listing declares where a worker may be based."""

    UNKNOWN = "unknown"
    WORLDWIDE = "worldwide"
    RESTRICTED = "restricted"


class VisaSponsorship(StrEnum):
    """Explicit visa-sponsorship evidence present in a job listing."""

    UNKNOWN = "unknown"
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class EmploymentType(StrEnum):
    """Supported employment relationships."""

    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACT = "contract"
    TEMPORARY = "temporary"
    INTERNSHIP = "internship"


class ProfileSourceType(StrEnum):
    """Inputs from which a normalized candidate profile can be built."""

    RESUME = "resume"
    WEBSITE = "website"
    MANUAL = "manual"


class TriggerType(StrEnum):
    """Ways the reusable workflow may be started."""

    MANUAL = "manual"
    SCHEDULED = "scheduled"


class SearchRunStatus(StrEnum):
    """Lifecycle states of a search run."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL_SUCCESS = "partial_success"
    FAILED = "failed"


class NotificationStatus(StrEnum):
    """Lifecycle states used to enforce notification idempotency."""

    PENDING = "pending"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"


class JobRecommendation(StrEnum):
    """Human-readable action produced by semantic scoring."""

    STRONG_APPLY = "strong_apply"
    APPLY = "apply"
    CONSIDER = "consider"
    SKIP = "skip"


class ProviderSearchStatus(StrEnum):
    """Outcome of one provider invocation."""

    SUCCESS = "success"
    FAILED = "failed"


class DuplicateReason(StrEnum):
    """Deterministic evidence used to identify the same job posting."""

    PROVIDER_EXTERNAL_ID = "provider_external_id"
    CANONICAL_URL = "canonical_url"
    CONTENT_SIGNATURE = "content_signature"
