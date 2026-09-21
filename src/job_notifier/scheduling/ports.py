"""Execution and claim-store contracts for schedule orchestration."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from job_notifier.domain.enums import TriggerType
from job_notifier.domain.schedules import ScheduleClaim
from job_notifier.graph.state import JobSearchState


class SearchRunExecutor(Protocol):
    async def execute(
        self,
        *,
        user_id: UUID,
        search_run_id: UUID,
        schedule_id: UUID | None,
        trigger_type: TriggerType,
    ) -> JobSearchState: ...


class DispatchScheduleStore(Protocol):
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
