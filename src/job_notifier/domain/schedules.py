"""User-owned recurring job-search schedules."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from job_notifier.domain.base import DomainModel, require_aware
from job_notifier.domain.scheduling import normalize_cron_expression


class JobSearchSchedule(DomainModel):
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
        return require_aware(value, getattr(info, "field_name", "timestamp"))


@dataclass(frozen=True, slots=True)
class ScheduleClaim:
    schedule: JobSearchSchedule
    claim_token: UUID
    scheduled_for: datetime
    claimed_until: datetime


class ScheduleRepository(Protocol):
    async def add(self, schedule: JobSearchSchedule) -> None: ...

    async def get(
        self,
        *,
        user_id: UUID,
        schedule_id: UUID,
    ) -> JobSearchSchedule | None: ...

    async def list_for_user(self, *, user_id: UUID) -> Sequence[JobSearchSchedule]: ...

    async def update(self, schedule: JobSearchSchedule) -> JobSearchSchedule | None: ...

    async def delete(self, *, user_id: UUID, schedule_id: UUID) -> bool: ...

    async def claim_due(
        self,
        *,
        now: datetime,
        claimed_until: datetime,
        limit: int,
    ) -> Sequence[ScheduleClaim]: ...

    async def complete_claim(
        self,
        *,
        user_id: UUID,
        schedule_id: UUID,
        claim_token: UUID,
        last_run_at: datetime,
        next_run_at: datetime,
    ) -> JobSearchSchedule | None: ...

    async def release_claim(
        self,
        *,
        user_id: UUID,
        schedule_id: UUID,
        claim_token: UUID,
    ) -> bool: ...
