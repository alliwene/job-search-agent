"""Get one owner-scoped discovered job."""

from dataclasses import dataclass
from uuid import UUID

from job_notifier.application.principal import user_id
from job_notifier.application.unit_of_work import JobUnitOfWorkFactory
from job_notifier.domain.jobs import JobPosting
from job_notifier.domain.users import AuthenticatedPrincipal
from job_notifier.exceptions import EntityNotFoundError


@dataclass(slots=True)
class GetJob:
    unit_of_work_factory: JobUnitOfWorkFactory

    async def execute(
        self,
        *,
        principal: AuthenticatedPrincipal,
        job_id: UUID,
    ) -> JobPosting:
        async with self.unit_of_work_factory() as unit_of_work:
            job = await unit_of_work.jobs.get(
                user_id=user_id(principal),
                job_id=job_id,
            )
        if job is None:
            raise EntityNotFoundError("job does not exist")
        return job
