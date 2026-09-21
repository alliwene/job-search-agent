"""Dispatch due schedules."""

from dataclasses import dataclass

from job_notifier.application.runs.ports import ScheduleDispatcher
from job_notifier.scheduling.models import DispatchBatchResult


@dataclass(slots=True)
class DispatchDue:
    dispatcher: ScheduleDispatcher

    async def execute(self, *, principal: object) -> DispatchBatchResult:
        del principal
        return await self.dispatcher.dispatch_due()
