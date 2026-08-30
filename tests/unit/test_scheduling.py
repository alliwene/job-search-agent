"""Timezone calculation, stable run identity, and dispatcher behavior tests."""

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from pydantic import ValidationError

from job_notifier.domain.enums import TriggerType
from job_notifier.domain.models import JobSearchSchedule
from job_notifier.domain.scheduling import next_utc_occurrence
from job_notifier.graph.state import JobSearchState
from job_notifier.persistence.repositories.schedules import ScheduleClaim
from job_notifier.scheduling.dispatcher import DueScheduleDispatcher, scheduled_search_run_id
from job_notifier.scheduling.manual import ManualRunService
from job_notifier.scheduling.models import DispatchOutcomeStatus

_NOW = datetime(2026, 8, 30, 8, 0, tzinfo=UTC)
_USER_ID = UUID(int=1)
_PROFILE_ID = UUID(int=2)


class _ScheduleStore:
    def __init__(
        self,
        claims: Sequence[ScheduleClaim],
        *,
        existing_runs: frozenset[UUID] = frozenset(),
    ) -> None:
        self.claims = tuple(claims)
        self.existing_runs = existing_runs
        self.completed: list[ScheduleClaim] = []
        self.released: list[ScheduleClaim] = []

    async def claim_due(
        self,
        *,
        now: datetime,
        limit: int,
        lease_seconds: float,
    ) -> Sequence[ScheduleClaim]:
        assert now == _NOW
        assert limit >= len(self.claims)
        assert lease_seconds == 60
        return self.claims

    async def complete_claim(
        self,
        *,
        claim: ScheduleClaim,
        completed_at: datetime,
    ) -> object:
        assert completed_at == _NOW
        self.completed.append(claim)
        return claim.schedule

    async def release_claim(self, claim: ScheduleClaim) -> bool:
        self.released.append(claim)
        return True

    async def search_run_exists(self, *, user_id: UUID, run_id: UUID) -> bool:
        assert user_id == _USER_ID
        return run_id in self.existing_runs


class _Executor:
    def __init__(
        self,
        *,
        failing_schedule_ids: frozenset[UUID] = frozenset(),
        delay_seconds: float = 0,
    ) -> None:
        self.failing_schedule_ids = failing_schedule_ids
        self.delay_seconds = delay_seconds
        self.calls: list[tuple[UUID, UUID, UUID | None, TriggerType]] = []
        self.active_calls = 0
        self.max_active_calls = 0

    async def execute(
        self,
        *,
        user_id: UUID,
        search_run_id: UUID,
        schedule_id: UUID | None,
        trigger_type: TriggerType,
    ) -> JobSearchState:
        self.calls.append((user_id, search_run_id, schedule_id, trigger_type))
        self.active_calls += 1
        self.max_active_calls = max(self.max_active_calls, self.active_calls)
        try:
            if self.delay_seconds:
                await asyncio.sleep(self.delay_seconds)
            if schedule_id in self.failing_schedule_ids:
                raise RuntimeError("sensitive provider failure")
            return {"status": "success", "selected_job_ids": []}
        finally:
            self.active_calls -= 1


def _claim(schedule_id: int, *, scheduled_for: datetime = _NOW) -> ScheduleClaim:
    schedule = JobSearchSchedule(
        id=UUID(int=schedule_id),
        user_id=_USER_ID,
        profile_id=_PROFILE_ID,
        timezone="Africa/Lagos",
        local_cron_expression="0 9 * * 0",
        next_run_at=scheduled_for,
    )
    return ScheduleClaim(
        schedule=schedule,
        claim_token=UUID(int=100 + schedule_id),
        scheduled_for=scheduled_for,
        claimed_until=scheduled_for + timedelta(minutes=1),
    )


def test_next_occurrence_preserves_local_wall_time_across_dst() -> None:
    before_spring = next_utc_occurrence(
        expression="0 9 * * *",
        timezone="Europe/London",
        after=datetime(2026, 3, 28, 12, 0, tzinfo=UTC),
    )
    before_fall = next_utc_occurrence(
        expression="0 9 * * *",
        timezone="Europe/London",
        after=datetime(2026, 10, 24, 12, 0, tzinfo=UTC),
    )

    assert before_spring == datetime(2026, 3, 29, 8, 0, tzinfo=UTC)
    assert before_fall == datetime(2026, 10, 25, 9, 0, tzinfo=UTC)


def test_schedule_rejects_nonstandard_or_impossible_cron() -> None:
    with pytest.raises(ValidationError, match="five-field"):
        JobSearchSchedule(
            id=UUID(int=1),
            user_id=_USER_ID,
            profile_id=_PROFILE_ID,
            timezone="UTC",
            local_cron_expression="* * * * * *",
        )
    with pytest.raises(ValidationError, match="five-field"):
        JobSearchSchedule(
            id=UUID(int=1),
            user_id=_USER_ID,
            profile_id=_PROFILE_ID,
            timezone="UTC",
            local_cron_expression="0 0 31 2 *",
        )


def test_scheduled_run_identity_is_stable_per_occurrence() -> None:
    first = scheduled_search_run_id(schedule_id=UUID(int=10), scheduled_for=_NOW)
    retry = scheduled_search_run_id(schedule_id=UUID(int=10), scheduled_for=_NOW)
    next_week = scheduled_search_run_id(
        schedule_id=UUID(int=10),
        scheduled_for=_NOW + timedelta(days=7),
    )

    assert first == retry
    assert first != next_week


@pytest.mark.asyncio
async def test_dispatcher_isolates_failures_and_releases_only_failed_claims() -> None:
    successful = _claim(10)
    failed = _claim(11)
    store = _ScheduleStore((successful, failed))
    executor = _Executor(failing_schedule_ids=frozenset({failed.schedule.id}))
    dispatcher = DueScheduleDispatcher(
        schedules=store,
        executor=executor,
        batch_size=5,
        max_concurrency=2,
        run_timeout_seconds=30,
        claim_lease_seconds=60,
        clock=lambda: _NOW,
    )

    result = await dispatcher.dispatch_due()

    assert result.claimed_count == 2
    assert result.succeeded_count == 1
    assert result.failed_count == 1
    assert store.completed == [successful]
    assert store.released == [failed]
    assert tuple(outcome.status for outcome in result.outcomes) == (
        DispatchOutcomeStatus.SUCCESS,
        DispatchOutcomeStatus.DISPATCH_FAILED,
    )
    assert result.outcomes[1].error_code == "dispatch_failed"


@pytest.mark.asyncio
async def test_dispatcher_advances_retry_when_stable_run_already_exists() -> None:
    claim = _claim(12)
    run_id = scheduled_search_run_id(
        schedule_id=claim.schedule.id,
        scheduled_for=claim.scheduled_for,
    )
    store = _ScheduleStore((claim,), existing_runs=frozenset({run_id}))
    executor = _Executor()
    dispatcher = DueScheduleDispatcher(
        schedules=store,
        executor=executor,
        batch_size=5,
        max_concurrency=1,
        run_timeout_seconds=30,
        claim_lease_seconds=60,
        clock=lambda: _NOW,
    )

    result = await dispatcher.dispatch_due()

    assert executor.calls == []
    assert store.completed == [claim]
    assert result.outcomes[0].status is DispatchOutcomeStatus.ALREADY_COMPLETED


@pytest.mark.asyncio
async def test_dispatcher_enforces_concurrency_and_timeout_bounds() -> None:
    claims = (_claim(20), _claim(21), _claim(22))
    store = _ScheduleStore(claims)
    executor = _Executor(delay_seconds=0.02)
    dispatcher = DueScheduleDispatcher(
        schedules=store,
        executor=executor,
        batch_size=3,
        max_concurrency=2,
        run_timeout_seconds=1,
        claim_lease_seconds=60,
        clock=lambda: _NOW,
    )

    result = await dispatcher.dispatch_due()

    assert result.succeeded_count == 3
    assert executor.max_active_calls == 2

    timeout_store = _ScheduleStore((_claim(23),))
    timeout_dispatcher = DueScheduleDispatcher(
        schedules=timeout_store,
        executor=_Executor(delay_seconds=0.02),
        batch_size=1,
        max_concurrency=1,
        run_timeout_seconds=0.001,
        claim_lease_seconds=60,
        clock=lambda: _NOW,
    )
    timeout_result = await timeout_dispatcher.dispatch_due()

    assert timeout_result.outcomes[0].error_code == "run_timeout"
    assert timeout_store.released == [timeout_store.claims[0]]


@pytest.mark.asyncio
async def test_manual_run_uses_same_executor_without_schedule_identity() -> None:
    executor = _Executor()
    run_id = UUID(int=900)
    result = await ManualRunService(
        executor=executor,
        uuid_factory=lambda: run_id,
    ).run_now(user_id=_USER_ID)

    assert result.search_run_id == run_id
    assert executor.calls == [(_USER_ID, run_id, None, TriggerType.MANUAL)]
