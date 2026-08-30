"""Strongly typed, infrastructure-independent business models."""

import re
from datetime import date, datetime
from typing import TypeVar
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator

from job_notifier.domain.enums import (
    EmploymentType,
    LocationPolicy,
    NotificationStatus,
    ProfileSourceType,
    RemoteEligibilityScope,
    SearchRunStatus,
    TriggerType,
    VisaSponsorship,
    WorkArrangement,
)
from job_notifier.domain.scheduling import normalize_cron_expression

_DomainModelT = TypeVar("_DomainModelT", bound="DomainModel")
_EMAIL_DOMAIN_LABEL = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


def _unique_text(values: tuple[str, ...]) -> tuple[str, ...]:
    """Remove case-insensitive duplicates while preserving the user's order."""
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            result.append(value)
    return tuple(result)


def _normalize_country_codes(values: tuple[str, ...]) -> tuple[str, ...]:
    countries = tuple(country.upper() for country in values)
    if any(len(country) != 2 or not country.isalpha() for country in countries):
        raise ValueError("countries must contain two-letter country codes")
    return _unique_text(countries)


def _validate_remote_eligibility(
    *,
    scope: RemoteEligibilityScope,
    countries: tuple[str, ...],
) -> None:
    if scope is RemoteEligibilityScope.RESTRICTED and not countries:
        raise ValueError("restricted remote eligibility requires at least one country")
    if scope is not RemoteEligibilityScope.RESTRICTED and countries:
        raise ValueError("remote eligible countries require restricted remote eligibility")


def _require_aware(value: datetime | None, field_name: str) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise ValueError(f"{field_name} must include a timezone")
    return value


def _normalize_email_address(value: str | None) -> str | None:
    """Validate a practical mailbox address without accepting display-name syntax."""
    if value is None:
        return None
    address = value.strip()
    if not address:
        return None
    if len(address) > 320 or any(character.isspace() for character in address):
        raise ValueError("notification_email must be a valid email address")
    if address.count("@") != 1:
        raise ValueError("notification_email must be a valid email address")
    local_part, domain = address.rsplit("@", 1)
    labels = domain.rstrip(".").split(".")
    if (
        not local_part
        or len(local_part) > 64
        or local_part.startswith(".")
        or local_part.endswith(".")
        or ".." in local_part
        or len(labels) < 2
        or len(domain) > 255
        or any(not _EMAIL_DOMAIN_LABEL.fullmatch(label) for label in labels)
    ):
        raise ValueError("notification_email must be a valid email address")
    return f"{local_part}@{domain.rstrip('.').casefold()}"


class DomainModel(BaseModel):
    """Base configuration for immutable domain values."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class User(DomainModel):
    """Minimal multi-user ownership record."""

    id: UUID
    is_active: bool = True
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def validate_timestamps(cls, value: datetime, info: object) -> datetime:
        field_name = getattr(info, "field_name", "timestamp")
        validated = _require_aware(value, field_name)
        assert validated is not None
        return validated

    @model_validator(mode="after")
    def validate_updated_at(self) -> "User":
        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot be earlier than created_at")
        return self


class Education(DomainModel):
    """A candidate's formal education record."""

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
    """A professional certification held by a candidate."""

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
    """A role in a candidate's employment history."""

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
        return _unique_text(value)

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
        return _unique_text(value)

    def has_material_content(self) -> bool:
        """Return whether this source contains at least one professional fact."""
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
    """Pydantic structured output produced from explicit resume evidence."""


class ExtractedWebsiteProfile(ProfileFacts):
    """Pydantic structured output produced from explicit website evidence."""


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
        return _unique_text(value)


class SearchPreferences(DomainModel):
    """What a user wants next, deliberately separate from career history."""

    desired_titles: tuple[str, ...] = ()
    desired_seniority: tuple[str, ...] = ()
    desired_industries: tuple[str, ...] = ()
    preferred_locations: tuple[str, ...] = ()
    residence_country: str | None = Field(default=None, min_length=2, max_length=2)
    preferred_countries: tuple[str, ...] = ()
    work_authorization_countries: tuple[str, ...] = ()
    remote_work_countries: tuple[str, ...] = ()
    requires_visa_sponsorship: bool = False
    willing_to_relocate: bool = False
    location_policy: LocationPolicy = LocationPolicy.PREFER
    remote_preferences: tuple[WorkArrangement, ...] = ()
    minimum_salary: int | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, min_length=3, max_length=3)
    required_skills: tuple[str, ...] = ()
    required_keywords: tuple[str, ...] = ()
    preferred_skills: tuple[str, ...] = ()
    excluded_titles: tuple[str, ...] = ()
    excluded_companies: tuple[str, ...] = ()
    excluded_countries: tuple[str, ...] = ()
    excluded_keywords: tuple[str, ...] = ()
    employment_types: tuple[EmploymentType, ...] = ()
    max_job_age_days: int = Field(default=7, ge=1, le=365)
    minimum_match_score: int = Field(default=75, ge=0, le=100)
    max_queries_per_run: int = Field(default=8, ge=1, le=50)
    max_jobs_to_score_per_run: int = Field(default=30, ge=1, le=500)
    notification_email: str | None = Field(default=None, max_length=320)

    @field_validator(
        "desired_titles",
        "desired_seniority",
        "desired_industries",
        "preferred_locations",
        "required_skills",
        "required_keywords",
        "preferred_skills",
        "excluded_titles",
        "excluded_companies",
        "excluded_keywords",
    )
    @classmethod
    def deduplicate_text(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _unique_text(value)

    @field_validator("salary_currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        return value.upper() if value else value

    @field_validator("notification_email")
    @classmethod
    def normalize_notification_email(cls, value: str | None) -> str | None:
        return _normalize_email_address(value)

    @field_validator(
        "preferred_countries",
        "work_authorization_countries",
        "remote_work_countries",
        "excluded_countries",
    )
    @classmethod
    def normalize_countries(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_country_codes(value)

    @field_validator("residence_country")
    @classmethod
    def normalize_residence_country(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_country_codes((value,))[0]

    @model_validator(mode="after")
    def validate_salary(self) -> "SearchPreferences":
        if self.minimum_salary is not None and self.salary_currency is None:
            raise ValueError("salary_currency is required when minimum_salary is set")
        return self


class ProfileSource(DomainModel):
    """Immutable provenance and structured facts from one ingestion operation."""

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
        field_name = getattr(info, "field_name", "timestamp")
        return _require_aware(value, field_name)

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


class SearchQuery(DomainModel):
    """A bounded, structured provider search generated for a run."""

    query_id: UUID
    terms: str = Field(min_length=1, max_length=500)
    target_title: str = Field(min_length=1, max_length=200)
    location: str | None = None
    remote_only: bool = False
    rationale: str = Field(min_length=1, max_length=1_000)


class ProviderSearchTarget(DomainModel):
    """Per-user geographic overrides for one provider invocation."""

    country: str | None = Field(default=None, min_length=2, max_length=2)
    location: str | None = Field(default=None, min_length=1, max_length=500)

    @field_validator("country")
    @classmethod
    def normalize_country(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_country_codes((value,))[0]

    @model_validator(mode="after")
    def require_target_value(self) -> "ProviderSearchTarget":
        if self.country is None and self.location is None:
            raise ValueError("a provider search target requires a country or location")
        return self


class JobSearchRequest(DomainModel):
    """Provider-independent input to a job search adapter."""

    user_id: UUID
    search_run_id: UUID
    query: SearchQuery
    max_results: int = Field(default=50, ge=1, le=500)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    provider_targets: dict[str, ProviderSearchTarget] = Field(default_factory=dict)

    @field_validator("country")
    @classmethod
    def normalize_country(cls, value: str | None) -> str | None:
        return value.upper() if value else value

    @field_validator("provider_targets")
    @classmethod
    def normalize_provider_targets(
        cls,
        value: dict[str, ProviderSearchTarget],
    ) -> dict[str, ProviderSearchTarget]:
        normalized: dict[str, ProviderSearchTarget] = {}
        for provider, target in value.items():
            name = provider.strip().casefold()
            if not name:
                raise ValueError("provider target names cannot be empty")
            if name in normalized:
                raise ValueError("provider target names must be unique")
            normalized[name] = target
        return normalized


class RawJob(DomainModel):
    """A provider response retained only until normalization/persistence."""

    provider: str = Field(min_length=1)
    external_id: str | None = None
    external_id_is_stable: bool = False
    title: str = Field(min_length=1)
    company_name: str = Field(min_length=1)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    location: str | None = None
    remote_type: WorkArrangement | None = None
    remote_eligibility_scope: RemoteEligibilityScope = RemoteEligibilityScope.UNKNOWN
    remote_eligible_countries: tuple[str, ...] = ()
    visa_sponsorship: VisaSponsorship = VisaSponsorship.UNKNOWN
    description: str = Field(min_length=1)
    url: str = Field(min_length=1)
    salary_min: int | None = Field(default=None, ge=0)
    salary_max: int | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, min_length=3, max_length=3)
    employment_type: EmploymentType | None = None
    posted_at: datetime | None = None
    payload: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("posted_at")
    @classmethod
    def validate_posted_at(cls, value: datetime | None) -> datetime | None:
        return _require_aware(value, "posted_at")

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("url must be an absolute HTTP(S) URL")
        return value

    @field_validator("salary_currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        return value.upper() if value else value

    @field_validator("country")
    @classmethod
    def normalize_country(cls, value: str | None) -> str | None:
        if value is not None and not value.isalpha():
            raise ValueError("country must be a two-letter country code")
        return value.upper() if value else value

    @field_validator("remote_eligible_countries")
    @classmethod
    def normalize_remote_eligible_countries(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_country_codes(value)

    @model_validator(mode="after")
    def validate_salary(self) -> "RawJob":
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_max < self.salary_min
        ):
            raise ValueError("salary_max cannot be lower than salary_min")
        if (
            self.salary_min is not None or self.salary_max is not None
        ) and not self.salary_currency:
            raise ValueError("salary_currency is required when a salary bound is set")
        _validate_remote_eligibility(
            scope=self.remote_eligibility_scope,
            countries=self.remote_eligible_countries,
        )
        return self


class JobPosting(DomainModel):
    """Canonical job representation shared by every search provider."""

    id: UUID
    external_id: str | None = None
    external_id_is_stable: bool = False
    source: str = Field(min_length=1)
    company_name: str = Field(min_length=1)
    title: str = Field(min_length=1)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    location: str | None = None
    remote_type: WorkArrangement | None = None
    remote_eligibility_scope: RemoteEligibilityScope = RemoteEligibilityScope.UNKNOWN
    remote_eligible_countries: tuple[str, ...] = ()
    visa_sponsorship: VisaSponsorship = VisaSponsorship.UNKNOWN
    description: str = Field(min_length=1)
    salary_min: int | None = Field(default=None, ge=0)
    salary_max: int | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, min_length=3, max_length=3)
    posted_at: datetime | None = None
    discovered_at: datetime
    canonical_url: str = Field(min_length=1)
    employment_type: EmploymentType | None = None
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    canonical_key: str = Field(min_length=1, max_length=512)

    @field_validator("posted_at", "discovered_at")
    @classmethod
    def validate_timestamps(cls, value: datetime | None, info: object) -> datetime | None:
        field_name = getattr(info, "field_name", "timestamp")
        return _require_aware(value, field_name)

    @field_validator("canonical_url")
    @classmethod
    def validate_canonical_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("canonical_url must be an absolute HTTP(S) URL")
        return value

    @field_validator("salary_currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        return value.upper() if value else value

    @field_validator("country")
    @classmethod
    def normalize_country(cls, value: str | None) -> str | None:
        if value is not None and not value.isalpha():
            raise ValueError("country must be a two-letter country code")
        return value.upper() if value else value

    @field_validator("remote_eligible_countries")
    @classmethod
    def normalize_remote_eligible_countries(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_country_codes(value)

    @model_validator(mode="after")
    def validate_salary(self) -> "JobPosting":
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_max < self.salary_min
        ):
            raise ValueError("salary_max cannot be lower than salary_min")
        if (
            self.salary_min is not None or self.salary_max is not None
        ) and not self.salary_currency:
            raise ValueError("salary_currency is required when a salary bound is set")
        _validate_remote_eligibility(
            scope=self.remote_eligibility_scope,
            countries=self.remote_eligible_countries,
        )
        return self


class JobSearchSchedule(DomainModel):
    """A local-time recurring schedule owned by one user."""

    id: UUID
    user_id: UUID
    profile_id: UUID
    timezone: str = Field(min_length=1)
    local_cron_expression: str = Field(min_length=1)
    enabled: bool = True
    last_run_at: datetime | None = None
    next_run_at: datetime | None = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("timezone must be a valid IANA timezone") from error
        return value

    @field_validator("local_cron_expression")
    @classmethod
    def validate_cron_expression(cls, value: str) -> str:
        return normalize_cron_expression(value)

    @field_validator("last_run_at", "next_run_at")
    @classmethod
    def validate_timestamps(cls, value: datetime | None, info: object) -> datetime | None:
        field_name = getattr(info, "field_name", "timestamp")
        return _require_aware(value, field_name)


class SearchRun(DomainModel):
    """Business summary for one execution of the reusable workflow."""

    id: UUID
    user_id: UUID
    schedule_id: UUID | None = None
    profile_id: UUID
    profile_version: int = Field(ge=1)
    trigger_type: TriggerType
    started_at: datetime
    completed_at: datetime | None = None
    status: SearchRunStatus
    queries_generated: int = Field(default=0, ge=0)
    jobs_received: int = Field(default=0, ge=0)
    jobs_normalized: int = Field(default=0, ge=0)
    jobs_duplicate: int = Field(default=0, ge=0)
    jobs_filtered_out: int = Field(default=0, ge=0)
    jobs_scored: int = Field(default=0, ge=0)
    jobs_selected: int = Field(default=0, ge=0)
    notifications_sent: int = Field(default=0, ge=0)
    graph_version: str = Field(min_length=1)
    configuration_version: str = Field(min_length=1)
    langsmith_trace_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None

    @field_validator("started_at", "completed_at")
    @classmethod
    def validate_timestamps(cls, value: datetime | None, info: object) -> datetime | None:
        field_name = getattr(info, "field_name", "timestamp")
        return _require_aware(value, field_name)

    @model_validator(mode="after")
    def validate_lifecycle(self) -> "SearchRun":
        if self.completed_at and self.completed_at < self.started_at:
            raise ValueError("completed_at cannot be earlier than started_at")
        if (
            self.status
            in {
                SearchRunStatus.SUCCESS,
                SearchRunStatus.PARTIAL_SUCCESS,
                SearchRunStatus.FAILED,
            }
            and self.completed_at is None
        ):
            raise ValueError("completed_at is required for a terminal search run")
        return self


class Notification(DomainModel):
    """Persisted notification intent passed to a channel provider."""

    id: UUID
    user_id: UUID
    search_run_id: UUID
    channel: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)
    idempotency_key: str = Field(min_length=1, max_length=512)
    status: NotificationStatus = NotificationStatus.PENDING
    provider_message_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None

    @model_validator(mode="after")
    def validate_delivery_metadata(self) -> "Notification":
        if self.status is NotificationStatus.SENT and not self.provider_message_id:
            raise ValueError("provider_message_id is required for a sent notification")
        if self.status is NotificationStatus.FAILED and not self.error_code:
            raise ValueError("error_code is required for a failed notification")
        if self.status is not NotificationStatus.SENT and self.provider_message_id:
            raise ValueError("provider_message_id is only valid for a sent notification")
        if self.status is not NotificationStatus.FAILED and (self.error_code or self.error_message):
            raise ValueError("error metadata is only valid for a failed notification")
        return self


class NotificationResult(DomainModel):
    """Provider-independent outcome of sending a notification."""

    status: NotificationStatus
    provider_message_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None

    @model_validator(mode="after")
    def validate_status(self) -> "NotificationResult":
        if self.status is NotificationStatus.SENT and not self.provider_message_id:
            raise ValueError("provider_message_id is required for a sent notification")
        if self.status is NotificationStatus.FAILED and not self.error_code:
            raise ValueError("error_code is required for a failed notification")
        if self.status is not NotificationStatus.SENT and self.provider_message_id:
            raise ValueError("provider_message_id is only valid for a sent notification")
        if self.status is not NotificationStatus.FAILED and (self.error_code or self.error_message):
            raise ValueError("error metadata is only valid for a failed notification")
        return self
