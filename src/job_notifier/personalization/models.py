"""Application inputs and results for personalization workflows."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from job_notifier.domain.jobs import SearchPreferences
from job_notifier.domain.profiles import (
    CandidateProfile,
    ProfileFacts,
)


@dataclass(frozen=True, slots=True)
class ParsedWebsite:
    """Clean website text and reproducibility metadata."""

    source_url: str
    final_url: str
    text: str = field(repr=False)
    content_hash: str
    fetched_at: datetime
    http_status: int
    parser_version: str = "website_html_v1"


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
