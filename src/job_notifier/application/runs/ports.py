"""Search-run execution contracts consumed by API use cases."""

from typing import Protocol
from uuid import UUID

from job_notifier.scheduling.models import DispatchBatchResult, RunDispatchResult


class ManualRunner(Protocol):
    async def run_now(self, *, user_id: UUID) -> RunDispatchResult: ...


class ScheduleDispatcher(Protocol):
    async def dispatch_due(self) -> DispatchBatchResult: ...
