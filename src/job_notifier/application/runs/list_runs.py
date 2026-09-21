"""List recent owner-scoped search runs."""

from dataclasses import dataclass

from job_notifier.application.principal import user_id
from job_notifier.application.unit_of_work import RunUnitOfWorkFactory
from job_notifier.domain.runs import SearchRun
from job_notifier.domain.users import AuthenticatedPrincipal


@dataclass(slots=True)
class ListRuns:
    unit_of_work_factory: RunUnitOfWorkFactory

    async def execute(
        self,
        *,
        principal: AuthenticatedPrincipal,
        limit: int,
    ) -> list[SearchRun]:
        async with self.unit_of_work_factory() as unit_of_work:
            runs = await unit_of_work.search_runs.list_recent(
                user_id=user_id(principal),
                limit=limit,
            )
        return list(runs)
