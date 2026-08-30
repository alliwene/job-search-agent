"""Transactional schedule CRUD and claim lifecycle service."""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from job_notifier.domain.models import JobSearchSchedule
from job_notifier.domain.scheduling import next_utc_occurrence
from job_notifier.exceptions import EntityNotFoundError, ScheduleClaimLostError
from job_notifier.persistence.database import Database
from job_notifier.persistence.repositories.schedules import ScheduleClaim
from job_notifier.persistence.unit_of_work import SqlAlchemyUnitOfWork, UnitOfWork
from job_notifier.scheduling.models import ScheduleCreate, ScheduleUpdate

UnitOfWorkFactory = Callable[[], UnitOfWork]
Clock = Callable[[], datetime]
UuidFactory = Callable[[], UUID]


def create_schedule_service(database: Database) -> "ScheduleService":
    """Compose schedule management from the process-level database owner."""
    return ScheduleService(
        unit_of_work_factory=lambda: SqlAlchemyUnitOfWork(database.session_factory)
    )


class ScheduleService:
    """Manage owner-scoped schedules and short transactional dispatch claims."""

    def __init__(
        self,
        *,
        unit_of_work_factory: UnitOfWorkFactory,
        clock: Clock | None = None,
        uuid_factory: UuidFactory = uuid4,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._clock = clock or (lambda: datetime.now(UTC))
        self._uuid_factory = uuid_factory

    async def create(self, *, user_id: UUID, values: ScheduleCreate) -> JobSearchSchedule:
        """Create an independently addressable schedule for an active user's profile."""
        now = self._now()
        async with self._unit_of_work_factory() as unit_of_work:
            user = await unit_of_work.users.get(user_id)
            if user is None or not user.is_active:
                raise EntityNotFoundError("active schedule user does not exist")
            profile = await unit_of_work.profiles.get_latest(
                user_id=user_id,
                profile_id=values.profile_id,
            )
            if profile is None:
                raise EntityNotFoundError("schedule profile does not exist")
            schedule = JobSearchSchedule(
                id=self._uuid_factory(),
                user_id=user_id,
                profile_id=values.profile_id,
                timezone=values.timezone,
                local_cron_expression=values.local_cron_expression,
                enabled=values.enabled,
                next_run_at=(
                    next_utc_occurrence(
                        expression=values.local_cron_expression,
                        timezone=values.timezone,
                        after=now,
                    )
                    if values.enabled
                    else None
                ),
            )
            await unit_of_work.schedules.add(schedule)
            await unit_of_work.commit()
            return schedule

    async def get(self, *, user_id: UUID, schedule_id: UUID) -> JobSearchSchedule:
        """Return one owner-scoped schedule or fail without revealing another owner."""
        async with self._unit_of_work_factory() as unit_of_work:
            schedule = await unit_of_work.schedules.get(
                user_id=user_id,
                schedule_id=schedule_id,
            )
        if schedule is None:
            raise EntityNotFoundError("schedule does not exist")
        return schedule

    async def list_for_user(self, *, user_id: UUID) -> Sequence[JobSearchSchedule]:
        """List every independent schedule belonging to one user."""
        async with self._unit_of_work_factory() as unit_of_work:
            schedules = await unit_of_work.schedules.list_for_user(user_id=user_id)
        return tuple(schedules)

    async def update(
        self,
        *,
        user_id: UUID,
        schedule_id: UUID,
        values: ScheduleUpdate,
    ) -> JobSearchSchedule:
        """Update local-time policy and recompute the next UTC occurrence when needed."""
        now = self._now()
        async with self._unit_of_work_factory() as unit_of_work:
            current = await unit_of_work.schedules.get(
                user_id=user_id,
                schedule_id=schedule_id,
            )
            if current is None:
                raise EntityNotFoundError("schedule does not exist")
            profile_id = values.profile_id or current.profile_id
            if profile_id != current.profile_id:
                profile = await unit_of_work.profiles.get_latest(
                    user_id=user_id,
                    profile_id=profile_id,
                )
                if profile is None:
                    raise EntityNotFoundError("schedule profile does not exist")
            timezone = values.timezone or current.timezone
            expression = values.local_cron_expression or current.local_cron_expression
            enabled = values.enabled if values.enabled is not None else current.enabled
            policy_changed = (
                timezone != current.timezone
                or expression != current.local_cron_expression
                or enabled != current.enabled
            )
            next_run_at = current.next_run_at
            if not enabled:
                next_run_at = None
            elif policy_changed or next_run_at is None:
                next_run_at = next_utc_occurrence(
                    expression=expression,
                    timezone=timezone,
                    after=now,
                )
            updated_schedule = JobSearchSchedule(
                id=current.id,
                user_id=current.user_id,
                profile_id=profile_id,
                timezone=timezone,
                local_cron_expression=expression,
                enabled=enabled,
                last_run_at=current.last_run_at,
                next_run_at=next_run_at,
            )
            updated = await unit_of_work.schedules.update(updated_schedule)
            if updated is None:
                raise EntityNotFoundError("schedule does not exist")
            await unit_of_work.commit()
            return updated

    async def delete(self, *, user_id: UUID, schedule_id: UUID) -> None:
        """Delete future scheduling state without deleting historical search runs."""
        async with self._unit_of_work_factory() as unit_of_work:
            deleted = await unit_of_work.schedules.delete(
                user_id=user_id,
                schedule_id=schedule_id,
            )
            if not deleted:
                raise EntityNotFoundError("schedule does not exist")
            await unit_of_work.commit()

    async def claim_due(
        self,
        *,
        now: datetime,
        limit: int,
        lease_seconds: float,
    ) -> Sequence[ScheduleClaim]:
        """Claim one bounded due batch in a short transaction."""
        _require_aware(now, "dispatcher now")
        if lease_seconds <= 0:
            raise ValueError("schedule claim lease must be positive")
        async with self._unit_of_work_factory() as unit_of_work:
            claims = await unit_of_work.schedules.claim_due(
                now=now,
                claimed_until=now + timedelta(seconds=lease_seconds),
                limit=limit,
            )
            await unit_of_work.commit()
            return tuple(claims)

    async def complete_claim(
        self,
        *,
        claim: ScheduleClaim,
        completed_at: datetime,
    ) -> JobSearchSchedule:
        """Advance a completed occurrence and release its lease atomically."""
        _require_aware(completed_at, "schedule completion")
        next_run_at = next_utc_occurrence(
            expression=claim.schedule.local_cron_expression,
            timezone=claim.schedule.timezone,
            after=max(completed_at, claim.scheduled_for),
        )
        async with self._unit_of_work_factory() as unit_of_work:
            schedule = await unit_of_work.schedules.complete_claim(
                user_id=claim.schedule.user_id,
                schedule_id=claim.schedule.id,
                claim_token=claim.claim_token,
                last_run_at=completed_at,
                next_run_at=next_run_at,
            )
            if schedule is None:
                raise ScheduleClaimLostError("schedule dispatch claim is no longer owned")
            await unit_of_work.commit()
            return schedule

    async def release_claim(self, claim: ScheduleClaim) -> bool:
        """Make a failed occurrence immediately eligible for a later dispatcher retry."""
        async with self._unit_of_work_factory() as unit_of_work:
            released = await unit_of_work.schedules.release_claim(
                user_id=claim.schedule.user_id,
                schedule_id=claim.schedule.id,
                claim_token=claim.claim_token,
            )
            await unit_of_work.commit()
            return released

    async def search_run_exists(self, *, user_id: UUID, run_id: UUID) -> bool:
        """Detect an occurrence already persisted before a worker retry."""
        async with self._unit_of_work_factory() as unit_of_work:
            run = await unit_of_work.search_runs.get(user_id=user_id, run_id=run_id)
        return run is not None

    def _now(self) -> datetime:
        now = self._clock()
        _require_aware(now, "schedule clock")
        return now


def _require_aware(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} must be timezone-aware")


__all__ = ["ScheduleService", "create_schedule_service"]
