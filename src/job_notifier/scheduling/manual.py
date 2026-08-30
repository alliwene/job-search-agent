"""Manual run service that uses the same executor as scheduled dispatch."""

from collections.abc import Callable
from uuid import UUID, uuid4

from job_notifier.domain.enums import TriggerType
from job_notifier.scheduling.executor import SearchRunExecutor
from job_notifier.scheduling.models import RunDispatchResult

UuidFactory = Callable[[], UUID]


class ManualRunService:
    """Create an application-owned run identity and invoke the reusable graph."""

    def __init__(
        self,
        *,
        executor: SearchRunExecutor,
        uuid_factory: UuidFactory = uuid4,
    ) -> None:
        self._executor = executor
        self._uuid_factory = uuid_factory

    async def run_now(self, *, user_id: UUID) -> RunDispatchResult:
        """Run immediately for a trusted internal user resolved by the caller."""
        search_run_id = self._uuid_factory()
        state = await self._executor.execute(
            user_id=user_id,
            search_run_id=search_run_id,
            schedule_id=None,
            trigger_type=TriggerType.MANUAL,
        )
        return RunDispatchResult(search_run_id=search_run_id, state=dict(state))


__all__ = ["ManualRunService"]
