"""Get one owner-scoped search run."""

from dataclasses import dataclass
from uuid import UUID

from job_notifier.application.principal import user_id
from job_notifier.application.unit_of_work import RunUnitOfWorkFactory
from job_notifier.domain.runs import SearchRun
from job_notifier.domain.users import AuthenticatedPrincipal
from job_notifier.exceptions import EntityNotFoundError


@dataclass(slots=True)
class GetRun:
    unit_of_work_factory: RunUnitOfWorkFactory

    async def execute(
        self,
        *,
        principal: AuthenticatedPrincipal,
        run_id: UUID,
    ) -> SearchRun:
        async with self.unit_of_work_factory() as unit_of_work:
            run = await unit_of_work.search_runs.get(
                user_id=user_id(principal),
                run_id=run_id,
            )
        if run is None:
            raise EntityNotFoundError("search run does not exist")
        return run
