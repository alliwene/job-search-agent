"""Ownership-scoped schedule repository and transactional due-run claiming."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from job_notifier.domain.models import JobSearchSchedule
from job_notifier.persistence.orm import ScheduleRow, UserRow


@dataclass(frozen=True, slots=True)
class ScheduleClaim:
    """A leased due occurrence that only its claim token may finalize."""

    schedule: JobSearchSchedule
    claim_token: UUID
    scheduled_for: datetime
    claimed_until: datetime


class ScheduleRepository(Protocol):
    """Multiple independent schedules per user."""

    async def add(self, schedule: JobSearchSchedule) -> None:
        """Stage a schedule."""
        ...

    async def get(self, *, user_id: UUID, schedule_id: UUID) -> JobSearchSchedule | None:
        """Return a schedule only when it belongs to the supplied user."""
        ...

    async def list_for_user(self, *, user_id: UUID) -> Sequence[JobSearchSchedule]:
        """List all schedules belonging to one user."""
        ...

    async def update(self, schedule: JobSearchSchedule) -> JobSearchSchedule | None:
        """Replace mutable schedule fields without changing ownership."""
        ...

    async def delete(self, *, user_id: UUID, schedule_id: UUID) -> bool:
        """Delete one user-owned schedule while retaining run history."""
        ...

    async def claim_due(
        self,
        *,
        now: datetime,
        claimed_until: datetime,
        limit: int,
    ) -> Sequence[ScheduleClaim]:
        """Lease due schedules belonging to active users using skip-locked rows."""
        ...

    async def complete_claim(
        self,
        *,
        user_id: UUID,
        schedule_id: UUID,
        claim_token: UUID,
        last_run_at: datetime,
        next_run_at: datetime,
    ) -> JobSearchSchedule | None:
        """Advance an occurrence only while the caller still owns its lease."""
        ...

    async def release_claim(
        self,
        *,
        user_id: UUID,
        schedule_id: UUID,
        claim_token: UUID,
    ) -> bool:
        """Release a failed occurrence for a later retry."""
        ...


class SqlAlchemyScheduleRepository:
    """SQLAlchemy schedule storage with PostgreSQL-safe concurrent claiming."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, schedule: JobSearchSchedule) -> None:
        self._session.add(
            ScheduleRow(
                id=schedule.id,
                user_id=schedule.user_id,
                profile_id=schedule.profile_id,
                timezone=schedule.timezone,
                local_cron_expression=schedule.local_cron_expression,
                enabled=schedule.enabled,
                last_run_at=schedule.last_run_at,
                next_run_at=schedule.next_run_at,
            )
        )

    async def get(
        self,
        *,
        user_id: UUID,
        schedule_id: UUID,
    ) -> JobSearchSchedule | None:
        statement = select(ScheduleRow).where(
            ScheduleRow.user_id == user_id,
            ScheduleRow.id == schedule_id,
        )
        row = (await self._session.execute(statement)).scalar_one_or_none()
        return _to_domain(row) if row else None

    async def list_for_user(self, *, user_id: UUID) -> Sequence[JobSearchSchedule]:
        statement = (
            select(ScheduleRow)
            .where(ScheduleRow.user_id == user_id)
            .order_by(ScheduleRow.next_run_at.asc(), ScheduleRow.id.asc())
        )
        rows = (await self._session.execute(statement)).scalars().all()
        return tuple(_to_domain(row) for row in rows)

    async def update(self, schedule: JobSearchSchedule) -> JobSearchSchedule | None:
        statement = (
            select(ScheduleRow)
            .where(
                ScheduleRow.user_id == schedule.user_id,
                ScheduleRow.id == schedule.id,
            )
            .with_for_update()
        )
        row = (await self._session.execute(statement)).scalar_one_or_none()
        if row is None:
            return None
        row.profile_id = schedule.profile_id
        row.timezone = schedule.timezone
        row.local_cron_expression = schedule.local_cron_expression
        row.enabled = schedule.enabled
        row.last_run_at = schedule.last_run_at
        row.next_run_at = schedule.next_run_at
        row.claim_token = None
        row.claimed_until = None
        await self._session.flush()
        return _to_domain(row)

    async def delete(self, *, user_id: UUID, schedule_id: UUID) -> bool:
        statement = (
            select(ScheduleRow)
            .where(
                ScheduleRow.user_id == user_id,
                ScheduleRow.id == schedule_id,
            )
            .with_for_update()
        )
        row = (await self._session.execute(statement)).scalar_one_or_none()
        if row is None:
            return False
        await self._session.delete(row)
        return True

    async def claim_due(
        self,
        *,
        now: datetime,
        claimed_until: datetime,
        limit: int,
    ) -> Sequence[ScheduleClaim]:
        if limit < 1:
            raise ValueError("schedule claim limit must be positive")
        statement = (
            select(ScheduleRow)
            .join(UserRow, UserRow.id == ScheduleRow.user_id)
            .where(
                ScheduleRow.enabled.is_(True),
                ScheduleRow.next_run_at.is_not(None),
                ScheduleRow.next_run_at <= now,
                UserRow.is_active.is_(True),
                or_(
                    ScheduleRow.claimed_until.is_(None),
                    ScheduleRow.claimed_until <= now,
                ),
            )
            .order_by(ScheduleRow.next_run_at.asc(), ScheduleRow.id.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        rows = (await self._session.execute(statement)).scalars().all()
        claims: list[ScheduleClaim] = []
        for row in rows:
            scheduled_for = _aware_required(row.next_run_at)
            claim_token = uuid4()
            row.claim_token = claim_token
            row.claimed_until = claimed_until
            claims.append(
                ScheduleClaim(
                    schedule=_to_domain(row),
                    claim_token=claim_token,
                    scheduled_for=scheduled_for,
                    claimed_until=claimed_until,
                )
            )
        await self._session.flush()
        return tuple(claims)

    async def complete_claim(
        self,
        *,
        user_id: UUID,
        schedule_id: UUID,
        claim_token: UUID,
        last_run_at: datetime,
        next_run_at: datetime,
    ) -> JobSearchSchedule | None:
        statement = (
            select(ScheduleRow)
            .where(
                ScheduleRow.user_id == user_id,
                ScheduleRow.id == schedule_id,
                ScheduleRow.claim_token == claim_token,
            )
            .with_for_update()
        )
        row = (await self._session.execute(statement)).scalar_one_or_none()
        if row is None:
            return None
        row.last_run_at = last_run_at
        row.next_run_at = next_run_at
        row.claim_token = None
        row.claimed_until = None
        await self._session.flush()
        return _to_domain(row)

    async def release_claim(
        self,
        *,
        user_id: UUID,
        schedule_id: UUID,
        claim_token: UUID,
    ) -> bool:
        statement = (
            select(ScheduleRow)
            .where(
                ScheduleRow.user_id == user_id,
                ScheduleRow.id == schedule_id,
                ScheduleRow.claim_token == claim_token,
            )
            .with_for_update()
        )
        row = (await self._session.execute(statement)).scalar_one_or_none()
        if row is None:
            return False
        row.claim_token = None
        row.claimed_until = None
        await self._session.flush()
        return True


def _to_domain(row: ScheduleRow) -> JobSearchSchedule:
    return JobSearchSchedule(
        id=row.id,
        user_id=row.user_id,
        profile_id=row.profile_id,
        timezone=row.timezone,
        local_cron_expression=row.local_cron_expression,
        enabled=row.enabled,
        last_run_at=_aware(row.last_run_at),
        next_run_at=_aware(row.next_run_at),
    )


def _aware(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


def _aware_required(value: datetime | None) -> datetime:
    aware = _aware(value)
    if aware is None:
        raise ValueError("claimed schedule is missing next_run_at")
    return aware


__all__ = ["ScheduleClaim", "ScheduleRepository", "SqlAlchemyScheduleRepository"]
