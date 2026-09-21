"""Search-run lifecycle summaries."""

from datetime import datetime
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from job_notifier.domain.base import DomainModel, require_aware
from job_notifier.domain.enums import SearchRunStatus, TriggerType


class SearchRun(DomainModel):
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
        return require_aware(value, getattr(info, "field_name", "timestamp"))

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
