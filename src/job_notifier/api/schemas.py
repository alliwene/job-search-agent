"""Explicit FastAPI request and response schemas; ORM rows never cross this boundary."""

from datetime import datetime
from typing import ClassVar, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from job_notifier.domain.enums import (
    EmploymentType,
    LocationPolicy,
    SearchRunStatus,
    TriggerType,
    WorkArrangement,
)
from job_notifier.domain.models import CandidateProfile, SearchPreferences, SearchRun
from job_notifier.domain.scheduling import normalize_cron_expression


class ApiModel(BaseModel):
    """Strict API schema defaults."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class MeResponse(ApiModel):
    """Current internal owner resolved from the validated external identity."""

    user_id: UUID
    is_active: bool
    permissions: tuple[str, ...]


class WebsitesRequest(ApiModel):
    """One bounded set of profile website URLs to ingest."""

    website_urls: tuple[str, ...] = Field(min_length=1, max_length=20)


class ProfileUpdateResponse(ApiModel):
    """Safe personalization result without source document contents."""

    profile: CandidateProfile
    search_preferences: SearchPreferences
    processed_source_ids: tuple[UUID, ...]
    reused_source_ids: tuple[UUID, ...]
    profile_version_created: bool
    warnings: tuple[str, ...]


class SearchPreferencesPatch(ApiModel):
    """Fields to merge into the caller's current search preferences."""

    desired_titles: tuple[str, ...] | None = None
    desired_seniority: tuple[str, ...] | None = None
    desired_industries: tuple[str, ...] | None = None
    preferred_locations: tuple[str, ...] | None = None
    residence_country: str | None = Field(default=None, min_length=2, max_length=2)
    preferred_countries: tuple[str, ...] | None = None
    work_authorization_countries: tuple[str, ...] | None = None
    remote_work_countries: tuple[str, ...] | None = None
    requires_visa_sponsorship: bool | None = None
    willing_to_relocate: bool | None = None
    location_policy: LocationPolicy | None = None
    remote_preferences: tuple[WorkArrangement, ...] | None = None
    minimum_salary: int | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, min_length=3, max_length=3)
    required_skills: tuple[str, ...] | None = None
    required_keywords: tuple[str, ...] | None = None
    preferred_skills: tuple[str, ...] | None = None
    excluded_titles: tuple[str, ...] | None = None
    excluded_companies: tuple[str, ...] | None = None
    excluded_countries: tuple[str, ...] | None = None
    excluded_keywords: tuple[str, ...] | None = None
    employment_types: tuple[EmploymentType, ...] | None = None
    max_job_age_days: int | None = Field(default=None, ge=1, le=365)
    minimum_match_score: int | None = Field(default=None, ge=0, le=100)
    max_queries_per_run: int | None = Field(default=None, ge=1, le=50)
    max_jobs_to_score_per_run: int | None = Field(default=None, ge=1, le=500)
    notification_email: str | None = Field(default=None, max_length=320)

    _NULLABLE_FIELDS: ClassVar[frozenset[str]] = frozenset(
        {
            "residence_country",
            "minimum_salary",
            "salary_currency",
            "notification_email",
        }
    )

    @model_validator(mode="after")
    def require_valid_change(self) -> "SearchPreferencesPatch":
        if not self.model_fields_set:
            raise ValueError("preference update must include at least one field")
        invalid_nulls = sorted(
            field_name
            for field_name in self.model_fields_set
            if field_name not in self._NULLABLE_FIELDS and getattr(self, field_name) is None
        )
        if invalid_nulls:
            raise ValueError(f"preference fields cannot be null: {', '.join(invalid_nulls)}")
        return self

    def changes(self) -> dict[str, object]:
        """Return only explicitly supplied fields for merge semantics."""
        return self.model_dump(exclude_unset=True)


class ScheduleCreateRequest(ApiModel):
    """Create one local-time recurring schedule."""

    profile_id: UUID
    timezone: str = Field(min_length=1, max_length=100)
    local_cron_expression: str = Field(min_length=1, max_length=255)
    enabled: bool = True

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("timezone must be an IANA timezone name") from error
        return value

    @field_validator("local_cron_expression")
    @classmethod
    def validate_cron(cls, value: str) -> str:
        return normalize_cron_expression(value)


class ScheduleUpdateRequest(ApiModel):
    """Patch mutable schedule policy fields."""

    profile_id: UUID | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=100)
    local_cron_expression: str | None = Field(default=None, min_length=1, max_length=255)
    enabled: bool | None = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("timezone must be an IANA timezone name") from error
        return value

    @field_validator("local_cron_expression")
    @classmethod
    def validate_cron(cls, value: str | None) -> str | None:
        return normalize_cron_expression(value) if value is not None else None

    @model_validator(mode="after")
    def require_change(self) -> "ScheduleUpdateRequest":
        if all(
            value is None
            for value in (
                self.profile_id,
                self.timezone,
                self.local_cron_expression,
                self.enabled,
            )
        ):
            raise ValueError("schedule update must include at least one field")
        return self


class ManualRunResponse(ApiModel):
    """Synchronous manual-run outcome without returning graph internals."""

    search_run_id: UUID
    status: str


class ManualRunRequest(ApiModel):
    """Explicit empty body; ownership is always derived from the principal."""


class AdminUserCreateRequest(ApiModel):
    """Pre-provision one approved subject from the configured Auth0 issuer."""

    subject: str = Field(min_length=1, max_length=512)
    is_active: bool = True


class AdminUserUpdateRequest(ApiModel):
    """Administrative account-lifecycle update."""

    is_active: bool


class UserResponse(ApiModel):
    """Non-secret internal user state."""

    id: UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime


class DispatchResponse(ApiModel):
    """Bounded service-dispatch summary."""

    started_at: datetime
    completed_at: datetime
    claimed_count: int
    succeeded_count: int
    failed_count: int


class SearchRunResponse(ApiModel):
    """Business run history with internal exception messages excluded."""

    id: UUID
    user_id: UUID
    schedule_id: UUID | None
    profile_id: UUID
    profile_version: int
    trigger_type: TriggerType
    started_at: datetime
    completed_at: datetime | None
    status: SearchRunStatus
    queries_generated: int
    jobs_received: int
    jobs_normalized: int
    jobs_duplicate: int
    jobs_filtered_out: int
    jobs_scored: int
    jobs_selected: int
    notifications_sent: int
    graph_version: str
    configuration_version: str
    langsmith_trace_id: str | None
    error_code: str | None

    @classmethod
    def from_domain(cls, run: SearchRun) -> Self:
        """Project one domain run through the public response-field allowlist."""
        return cls.model_validate(run.model_dump(include=set(cls.model_fields)))


__all__ = [
    "AdminUserCreateRequest",
    "AdminUserUpdateRequest",
    "DispatchResponse",
    "ManualRunRequest",
    "ManualRunResponse",
    "MeResponse",
    "ProfileUpdateResponse",
    "ScheduleCreateRequest",
    "ScheduleUpdateRequest",
    "SearchPreferencesPatch",
    "SearchRunResponse",
    "UserResponse",
    "WebsitesRequest",
]
