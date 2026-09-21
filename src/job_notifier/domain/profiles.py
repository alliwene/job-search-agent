"""Candidate profile facts, versions, and source provenance."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from job_notifier.domain.base import DomainModel, require_aware, unique_text
from job_notifier.domain.enums import ProfileSourceType
from job_notifier.domain.jobs import SearchPreferences


class Education(DomainModel):
    institution: str = Field(min_length=1)
    degree: str | None = None
    field_of_study: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    achievements: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_dates(self) -> "Education":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("education end_date cannot be earlier than start_date")
        return self


class Certification(DomainModel):
    name: str = Field(min_length=1)
    issuer: str | None = None
    issued_on: date | None = None
    expires_on: date | None = None
    credential_id: str | None = None
    credential_url: str | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> "Certification":
        if self.issued_on and self.expires_on and self.expires_on < self.issued_on:
            raise ValueError("certification expires_on cannot be earlier than issued_on")
        return self


class WorkExperience(DomainModel):
    company_name: str = Field(min_length=1)
    title: str = Field(min_length=1)
    location: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    description: str | None = None
    achievements: tuple[str, ...] = ()
    technologies: tuple[str, ...] = ()

    @field_validator("achievements", "technologies")
    @classmethod
    def deduplicate_text(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return unique_text(value)

    @model_validator(mode="after")
    def validate_dates(self) -> "WorkExperience":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("experience end_date cannot be earlier than start_date")
        return self


class ProfileFacts(DomainModel):
    """Professional facts contributed by one independently persisted source."""

    headline: str | None = None
    summary: str | None = None
    current_titles: tuple[str, ...] = ()
    historical_titles: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    technologies: tuple[str, ...] = ()
    industries: tuple[str, ...] = ()
    years_experience: float | None = Field(default=None, ge=0, le=100)
    education: tuple[Education, ...] = ()
    certifications: tuple[Certification, ...] = ()
    achievements: tuple[str, ...] = ()
    experience: tuple[WorkExperience, ...] = ()

    @field_validator(
        "current_titles",
        "historical_titles",
        "skills",
        "technologies",
        "industries",
        "achievements",
    )
    @classmethod
    def deduplicate_text(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return unique_text(value)

    def has_material_content(self) -> bool:
        return any(
            (
                self.headline,
                self.summary,
                self.current_titles,
                self.historical_titles,
                self.skills,
                self.technologies,
                self.industries,
                self.years_experience is not None,
                self.education,
                self.certifications,
                self.achievements,
                self.experience,
            )
        )


class ExtractedResumeProfile(ProfileFacts):
    """Structured output produced from explicit resume evidence."""


class ExtractedWebsiteProfile(ProfileFacts):
    """Structured output produced from explicit website evidence."""


class CandidateProfile(DomainModel):
    """An immutable normalized version of a user's professional history."""

    profile_id: UUID
    user_id: UUID
    version: int = Field(ge=1)
    headline: str | None = None
    summary: str | None = None
    current_titles: tuple[str, ...] = ()
    historical_titles: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    technologies: tuple[str, ...] = ()
    industries: tuple[str, ...] = ()
    years_experience: float | None = Field(default=None, ge=0, le=100)
    education: tuple[Education, ...] = ()
    certifications: tuple[Certification, ...] = ()
    achievements: tuple[str, ...] = ()
    experience: tuple[WorkExperience, ...] = ()
    source_ids: tuple[UUID, ...] = ()

    @field_validator(
        "current_titles",
        "historical_titles",
        "skills",
        "technologies",
        "industries",
        "achievements",
    )
    @classmethod
    def deduplicate_text(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return unique_text(value)


class ProfileSource(DomainModel):
    """Immutable provenance and facts from one ingestion operation."""

    id: UUID
    user_id: UUID
    source_type: ProfileSourceType
    source_key: str = Field(min_length=1, max_length=2_048)
    source_uri: str | None = None
    original_filename: str | None = Field(default=None, max_length=512)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    processing_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    facts: ProfileFacts
    parser_version: str = Field(min_length=1)
    extractor_version: str | None = None
    prompt_version: str | None = None
    model_name: str | None = None
    ingested_at: datetime
    fetched_at: datetime | None = None
    http_status: int | None = Field(default=None, ge=100, le=599)
    is_active: bool = True
    superseded_at: datetime | None = None

    @field_validator("ingested_at", "fetched_at", "superseded_at")
    @classmethod
    def validate_timestamps(cls, value: datetime | None, info: object) -> datetime | None:
        return require_aware(value, getattr(info, "field_name", "timestamp"))

    @model_validator(mode="after")
    def validate_source_metadata(self) -> "ProfileSource":
        if not self.facts.has_material_content():
            raise ValueError("a profile source must contain at least one professional fact")
        if self.source_type is ProfileSourceType.RESUME and not self.original_filename:
            raise ValueError("original_filename is required for a resume source")
        if self.source_type is ProfileSourceType.WEBSITE and (
            not self.source_uri or self.fetched_at is None or self.http_status is None
        ):
            raise ValueError(
                "source_uri, fetched_at, and http_status are required for a website source"
            )
        if self.is_active and self.superseded_at is not None:
            raise ValueError("an active source cannot have superseded_at")
        if not self.is_active and self.superseded_at is None:
            raise ValueError("an inactive source must have superseded_at")
        return self


class ProfileSourceRepository(Protocol):
    async def find_processed(
        self,
        *,
        user_id: UUID,
        processing_key: str,
    ) -> ProfileSource | None: ...

    async def list_active(self, *, user_id: UUID) -> Sequence[ProfileSource]: ...

    async def add(self, source: ProfileSource, *, superseded_at: datetime) -> None: ...

    async def activate(
        self,
        *,
        user_id: UUID,
        source_id: UUID,
        superseded_at: datetime,
    ) -> ProfileSource | None: ...

    async def deactivate_slot(
        self,
        *,
        user_id: UUID,
        source_type: ProfileSourceType,
        source_key: str,
        superseded_at: datetime,
    ) -> None: ...


class CandidateProfileRepository(Protocol):
    async def add(self, profile: CandidateProfile, *, content_hash: str) -> None: ...

    async def get_latest_for_user(self, *, user_id: UUID) -> CandidateProfile | None: ...

    async def get_latest(
        self,
        *,
        user_id: UUID,
        profile_id: UUID,
    ) -> CandidateProfile | None: ...

    async def get_version(
        self,
        *,
        user_id: UUID,
        profile_id: UUID,
        version: int,
    ) -> CandidateProfile | None: ...


class SearchPreferencesRepository(Protocol):
    async def get(
        self,
        *,
        user_id: UUID,
        profile_id: UUID,
    ) -> SearchPreferences | None: ...

    async def put(
        self,
        *,
        user_id: UUID,
        profile_id: UUID,
        preferences: SearchPreferences,
    ) -> None: ...
