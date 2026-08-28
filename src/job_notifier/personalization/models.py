"""Application inputs and results for personalization workflows."""

from dataclasses import dataclass, field
from uuid import UUID

from job_notifier.domain.models import CandidateProfile, ProfileFacts, SearchPreferences


@dataclass(frozen=True, slots=True)
class ResumeUpload:
    """Ephemeral resume bytes supplied to the ingestion boundary."""

    filename: str
    content: bytes = field(repr=False)
    content_type: str | None = None


@dataclass(frozen=True, slots=True)
class PersonalizationRequest:
    """All optional inputs used to update one user's personalized profile."""

    user_id: UUID
    resume: ResumeUpload | None = None
    website_urls: tuple[str, ...] = ()
    manual_facts: ProfileFacts | None = None
    search_preferences: SearchPreferences | None = None


@dataclass(frozen=True, slots=True)
class PersonalizationResult:
    """Versioned profile plus evidence reuse details."""

    profile: CandidateProfile
    search_preferences: SearchPreferences
    processed_source_ids: tuple[UUID, ...]
    reused_source_ids: tuple[UUID, ...]
    profile_version_created: bool
    warnings: tuple[str, ...] = ()
