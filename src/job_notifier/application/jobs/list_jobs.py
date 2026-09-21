"""List recently discovered owner-scoped jobs."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from job_notifier.application.principal import user_id
from job_notifier.application.unit_of_work import JobUnitOfWorkFactory
from job_notifier.domain.jobs import JobPosting
from job_notifier.domain.users import AuthenticatedPrincipal


@dataclass(slots=True)
class ListJobs:
    unit_of_work_factory: JobUnitOfWorkFactory

    async def execute(
        self,
        *,
        principal: AuthenticatedPrincipal,
        days: int,
        limit: int,
    ) -> list[JobPosting]:
        async with self.unit_of_work_factory() as unit_of_work:
            jobs = await unit_of_work.jobs.list_discovered_since(
                user_id=user_id(principal),
                discovered_since=datetime.now(UTC) - timedelta(days=days),
                limit=limit,
            )
        return list(jobs)
