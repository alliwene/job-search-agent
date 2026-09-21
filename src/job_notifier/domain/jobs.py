"""Job-search preferences, requests, provider records, and canonical jobs."""

import re
from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, JsonValue, field_validator, model_validator

from job_notifier.domain.base import (
    DomainModel,
    normalize_country_codes,
    require_aware,
    unique_text,
    validate_remote_eligibility,
)
from job_notifier.domain.enums import (
    EmploymentType,
    LocationPolicy,
    RemoteEligibilityScope,
    VisaSponsorship,
    WorkArrangement,
)

_EMAIL_DOMAIN_LABEL = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


def _normalize_email_address(value: str | None) -> str | None:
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


class SearchPreferences(DomainModel):
    """What a user wants next, separate from career history."""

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
        return unique_text(value)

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
        return normalize_country_codes(value)

    @field_validator("residence_country")
    @classmethod
    def normalize_residence_country(cls, value: str | None) -> str | None:
        return normalize_country_codes((value,))[0] if value is not None else None

    @model_validator(mode="after")
    def validate_salary(self) -> "SearchPreferences":
        if self.minimum_salary is not None and self.salary_currency is None:
            raise ValueError("salary_currency is required when minimum_salary is set")
        return self


class SearchQuery(DomainModel):
    query_id: UUID
    terms: str = Field(min_length=1, max_length=500)
    target_title: str = Field(min_length=1, max_length=200)
    location: str | None = None
    remote_only: bool = False
    rationale: str = Field(min_length=1, max_length=1_000)


class ProviderSearchTarget(DomainModel):
    country: str | None = Field(default=None, min_length=2, max_length=2)
    location: str | None = Field(default=None, min_length=1, max_length=500)

    @field_validator("country")
    @classmethod
    def normalize_country(cls, value: str | None) -> str | None:
        return normalize_country_codes((value,))[0] if value is not None else None

    @model_validator(mode="after")
    def require_target_value(self) -> "ProviderSearchTarget":
        if self.country is None and self.location is None:
            raise ValueError("a provider search target requires a country or location")
        return self


class JobSearchRequest(DomainModel):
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
        return require_aware(value, "posted_at")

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
        return normalize_country_codes(value)

    @model_validator(mode="after")
    def validate_salary(self) -> "RawJob":
        _validate_salary(self.salary_min, self.salary_max, self.salary_currency)
        validate_remote_eligibility(
            scope=self.remote_eligibility_scope,
            countries=self.remote_eligible_countries,
        )
        return self


class JobPosting(DomainModel):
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
        return require_aware(value, getattr(info, "field_name", "timestamp"))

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
        return normalize_country_codes(value)

    @model_validator(mode="after")
    def validate_salary(self) -> "JobPosting":
        _validate_salary(self.salary_min, self.salary_max, self.salary_currency)
        validate_remote_eligibility(
            scope=self.remote_eligibility_scope,
            countries=self.remote_eligible_countries,
        )
        return self


class JobRepository(Protocol):
    async def put(self, job: JobPosting) -> None: ...

    async def get(self, *, user_id: UUID, job_id: UUID) -> JobPosting | None: ...

    async def list_discovered_since(
        self,
        *,
        user_id: UUID,
        discovered_since: datetime,
        limit: int,
    ) -> Sequence[JobPosting]: ...


def _validate_salary(
    minimum: int | None,
    maximum: int | None,
    currency: str | None,
) -> None:
    if minimum is not None and maximum is not None and maximum < minimum:
        raise ValueError("salary_max cannot be lower than salary_min")
    if (minimum is not None or maximum is not None) and not currency:
        raise ValueError("salary_currency is required when a salary bound is set")
