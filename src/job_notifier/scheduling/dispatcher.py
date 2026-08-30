"""Bounded due-schedule dispatcher with retry-safe occurrence identities."""

import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid5

from job_notifier.domain.enums import TriggerType
from job_notifier.exceptions import ScheduleClaimLostError
from job_notifier.persistence.repositories.schedules import ScheduleClaim
from job_notifier.scheduling.executor import SearchRunExecutor
from job_notifier.scheduling.models import (
    DispatchBatchResult,
    DispatchOutcome,
    DispatchOutcomeStatus,
)

Clock = Callable[[], datetime]
_SCHEDULED_RUN_NAMESPACE = UUID("c6e6c03e-f8aa-4c99-a04d-dfe55c471a21")


class DispatchScheduleStore(Protocol):
    """Schedule persistence operations consumed by the worker."""

    async def claim_due(
        self,
        *,
        now: datetime,
        limit: int,
        lease_seconds: float,
    ) -> Sequence[ScheduleClaim]: ...

    async def complete_claim(
        self,
        *,
        claim: ScheduleClaim,
        completed_at: datetime,
    ) -> object: ...

    async def release_claim(self, claim: ScheduleClaim) -> bool: ...

    async def search_run_exists(self, *, user_id: UUID, run_id: UUID) -> bool: ...


def scheduled_search_run_id(*, schedule_id: UUID, scheduled_for: datetime) -> UUID:
    """Derive one stable run ID for retries of the same due occurrence."""
    if scheduled_for.tzinfo is None or scheduled_for.utcoffset() is None:
        raise ValueError("scheduled occurrence must be timezone-aware")
    occurrence = scheduled_for.astimezone(UTC).isoformat(timespec="seconds")
    return uuid5(_SCHEDULED_RUN_NAMESPACE, f"{schedule_id}:{occurrence}")


class DueScheduleDispatcher:
    """Claim a bounded batch, execute concurrently, and advance completed occurrences."""

    def __init__(
        self,
        *,
        schedules: DispatchScheduleStore,
        executor: SearchRunExecutor,
        batch_size: int,
        max_concurrency: int,
        run_timeout_seconds: float,
        claim_lease_seconds: float,
        clock: Clock | None = None,
    ) -> None:
        if batch_size < 1 or max_concurrency < 1:
            raise ValueError("dispatcher batch size and concurrency must be positive")
        if run_timeout_seconds <= 0 or claim_lease_seconds <= run_timeout_seconds:
            raise ValueError("dispatcher claim lease must exceed its positive run timeout")
        self._schedules = schedules
        self._executor = executor
        self._batch_size = batch_size
        self._max_concurrency = max_concurrency
        self._run_timeout_seconds = run_timeout_seconds
        self._claim_lease_seconds = claim_lease_seconds
        self._clock = clock or (lambda: datetime.now(UTC))

    async def dispatch_due(self) -> DispatchBatchResult:
        """Execute one Railway-friendly finite batch and return after all claims settle."""
        started_at = self._now()
        claims = await self._schedules.claim_due(
            now=started_at,
            limit=self._batch_size,
            lease_seconds=self._claim_lease_seconds,
        )
        semaphore = asyncio.Semaphore(self._max_concurrency)
        outcomes = await asyncio.gather(
            *(self._dispatch_claim(claim, semaphore) for claim in claims)
        )
        return DispatchBatchResult(
            started_at=started_at,
            completed_at=self._now(),
            outcomes=tuple(outcomes),
        )

    async def _dispatch_claim(
        self,
        claim: ScheduleClaim,
        semaphore: asyncio.Semaphore,
    ) -> DispatchOutcome:
        run_id = scheduled_search_run_id(
            schedule_id=claim.schedule.id,
            scheduled_for=claim.scheduled_for,
        )
        async with semaphore:
            try:
                if await self._schedules.search_run_exists(
                    user_id=claim.schedule.user_id,
                    run_id=run_id,
                ):
                    completed_at = self._now()
                    await self._schedules.complete_claim(
                        claim=claim,
                        completed_at=completed_at,
                    )
                    return self._outcome(
                        claim,
                        run_id,
                        status=DispatchOutcomeStatus.ALREADY_COMPLETED,
                    )

                async with asyncio.timeout(self._run_timeout_seconds):
                    state = await self._executor.execute(
                        user_id=claim.schedule.user_id,
                        search_run_id=run_id,
                        schedule_id=claim.schedule.id,
                        trigger_type=TriggerType.SCHEDULED,
                    )
                await self._schedules.complete_claim(
                    claim=claim,
                    completed_at=self._now(),
                )
                workflow_status = state.get("status")
                outcome_status = (
                    DispatchOutcomeStatus.WORKFLOW_FAILED
                    if workflow_status == "failed"
                    else DispatchOutcomeStatus.SUCCESS
                )
                return self._outcome(
                    claim,
                    run_id,
                    status=outcome_status,
                    workflow_status=workflow_status,
                )
            except TimeoutError:
                return self._outcome(
                    claim,
                    run_id,
                    status=DispatchOutcomeStatus.DISPATCH_FAILED,
                    error_code=await self._release_after_failure(claim, "run_timeout"),
                )
            except ScheduleClaimLostError:
                return self._outcome(
                    claim,
                    run_id,
                    status=DispatchOutcomeStatus.DISPATCH_FAILED,
                    error_code="claim_lost",
                )
            except Exception:
                return self._outcome(
                    claim,
                    run_id,
                    status=DispatchOutcomeStatus.DISPATCH_FAILED,
                    error_code=await self._release_after_failure(claim, "dispatch_failed"),
                )

    async def _release_after_failure(self, claim: ScheduleClaim, error_code: str) -> str:
        try:
            released = await self._schedules.release_claim(claim)
        except Exception:
            return "claim_release_failed"
        return error_code if released else "claim_release_failed"

    @staticmethod
    def _outcome(
        claim: ScheduleClaim,
        run_id: UUID,
        *,
        status: DispatchOutcomeStatus,
        workflow_status: str | None = None,
        error_code: str | None = None,
    ) -> DispatchOutcome:
        return DispatchOutcome(
            schedule_id=claim.schedule.id,
            user_id=claim.schedule.user_id,
            search_run_id=run_id,
            scheduled_for=claim.scheduled_for,
            status=status,
            workflow_status=workflow_status,
            error_code=error_code,
        )

    def _now(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("dispatcher clock must return a timezone-aware datetime")
        return now


__all__ = ["DueScheduleDispatcher", "scheduled_search_run_id"]
