"""Typed schedule-management and dispatch results."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from job_notifier.domain.scheduling import normalize_cron_expression


class SchedulingModel(BaseModel):
    """Immutable application-layer scheduling value."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class ScheduleCreate(SchedulingModel):
    """Fields accepted when creating one user-owned schedule."""

    profile_id: UUID
    timezone: str = Field(min_length=1)
    local_cron_expression: str = Field(min_length=1)
    enabled: bool = True

    @field_validator("local_cron_expression")
    @classmethod
    def validate_cron(cls, value: str) -> str:
        return normalize_cron_expression(value)


class ScheduleUpdate(SchedulingModel):
    """Partial mutable schedule fields for owner-scoped updates."""

    profile_id: UUID | None = None
    timezone: str | None = Field(default=None, min_length=1)
    local_cron_expression: str | None = Field(default=None, min_length=1)
    enabled: bool | None = None

    @field_validator("local_cron_expression")
    @classmethod
    def validate_cron(cls, value: str | None) -> str | None:
        return normalize_cron_expression(value) if value is not None else None

    @model_validator(mode="after")
    def require_change(self) -> "ScheduleUpdate":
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


class DispatchOutcomeStatus(StrEnum):
    """Operational outcome for one claimed occurrence."""

    SUCCESS = "success"
    WORKFLOW_FAILED = "workflow_failed"
    ALREADY_COMPLETED = "already_completed"
    DISPATCH_FAILED = "dispatch_failed"


class DispatchOutcome(SchedulingModel):
    """Sanitized outcome for one scheduled occurrence."""

    schedule_id: UUID
    user_id: UUID
    search_run_id: UUID
    scheduled_for: datetime
    status: DispatchOutcomeStatus
    workflow_status: str | None = None
    error_code: str | None = None


class DispatchBatchResult(SchedulingModel):
    """Bounded dispatcher summary suitable for structured logs and CLI output."""

    started_at: datetime
    completed_at: datetime
    outcomes: tuple[DispatchOutcome, ...] = ()

    @property
    def claimed_count(self) -> int:
        return len(self.outcomes)

    @property
    def succeeded_count(self) -> int:
        return sum(
            outcome.status
            in {DispatchOutcomeStatus.SUCCESS, DispatchOutcomeStatus.ALREADY_COMPLETED}
            for outcome in self.outcomes
        )

    @property
    def failed_count(self) -> int:
        return self.claimed_count - self.succeeded_count


class RunDispatchResult(SchedulingModel):
    """Identity and JSON-safe graph result for a manual or scheduled invocation."""

    search_run_id: UUID
    state: dict[str, object]


__all__ = [
    "DispatchBatchResult",
    "DispatchOutcome",
    "DispatchOutcomeStatus",
    "RunDispatchResult",
    "ScheduleCreate",
    "ScheduleUpdate",
]
