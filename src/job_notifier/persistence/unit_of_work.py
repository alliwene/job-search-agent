"""Explicit transaction boundary for repository operations."""

from types import TracebackType
from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from job_notifier.domain.history_repositories import (
    JobEvaluationRepository,
    JobFilterResultRepository,
    JobObservationRepository,
    SearchProviderRunRepository,
    SearchQueryRepository,
    SearchRunRepository,
)
from job_notifier.domain.jobs import JobRepository
from job_notifier.domain.notifications import NotificationRepository
from job_notifier.domain.profiles import (
    CandidateProfileRepository,
    ProfileSourceRepository,
    SearchPreferencesRepository,
)
from job_notifier.domain.schedules import ScheduleRepository
from job_notifier.domain.users import (
    UserIdentityRepository,
    UserRepository,
)
from job_notifier.persistence.repositories.identities import SqlAlchemyUserIdentityRepository
from job_notifier.persistence.repositories.jobs import (
    SqlAlchemyJobEvaluationRepository,
    SqlAlchemyJobFilterResultRepository,
    SqlAlchemyJobObservationRepository,
    SqlAlchemyJobRepository,
)
from job_notifier.persistence.repositories.notifications import (
    SqlAlchemyNotificationRepository,
)
from job_notifier.persistence.repositories.profile_sources import (
    SqlAlchemyProfileSourceRepository,
)
from job_notifier.persistence.repositories.profiles import (
    SqlAlchemyCandidateProfileRepository,
    SqlAlchemySearchPreferencesRepository,
)
from job_notifier.persistence.repositories.runs import (
    SqlAlchemySearchProviderRunRepository,
    SqlAlchemySearchQueryRepository,
    SqlAlchemySearchRunRepository,
)
from job_notifier.persistence.repositories.schedules import SqlAlchemyScheduleRepository
from job_notifier.persistence.repositories.users import SqlAlchemyUserRepository


class SqlAlchemyUnitOfWork:
    """One SQLAlchemy session and transaction per application operation."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._session: AsyncSession | None = None
        self._committed = False
        self.users: UserRepository
        self.user_identities: UserIdentityRepository
        self.profile_sources: ProfileSourceRepository
        self.profiles: CandidateProfileRepository
        self.search_preferences: SearchPreferencesRepository
        self.search_runs: SearchRunRepository
        self.search_queries: SearchQueryRepository
        self.provider_runs: SearchProviderRunRepository
        self.jobs: JobRepository
        self.job_observations: JobObservationRepository
        self.filter_results: JobFilterResultRepository
        self.evaluations: JobEvaluationRepository
        self.notifications: NotificationRepository
        self.schedules: ScheduleRepository

    async def __aenter__(self) -> Self:
        if self._session is not None:
            raise RuntimeError("unit of work cannot be entered more than once")
        self._session = self._session_factory()
        self._committed = False
        self.users = SqlAlchemyUserRepository(self._session)
        self.user_identities = SqlAlchemyUserIdentityRepository(self._session)
        self.profile_sources = SqlAlchemyProfileSourceRepository(self._session)
        self.profiles = SqlAlchemyCandidateProfileRepository(self._session)
        self.search_preferences = SqlAlchemySearchPreferencesRepository(self._session)
        self.search_runs = SqlAlchemySearchRunRepository(self._session)
        self.search_queries = SqlAlchemySearchQueryRepository(self._session)
        self.provider_runs = SqlAlchemySearchProviderRunRepository(self._session)
        self.jobs = SqlAlchemyJobRepository(self._session)
        self.job_observations = SqlAlchemyJobObservationRepository(self._session)
        self.filter_results = SqlAlchemyJobFilterResultRepository(self._session)
        self.evaluations = SqlAlchemyJobEvaluationRepository(self._session)
        self.notifications = SqlAlchemyNotificationRepository(self._session)
        self.schedules = SqlAlchemyScheduleRepository(self._session)
        return self

    async def __aexit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        session = self._require_session()
        try:
            if exception_type is not None or not self._committed:
                await session.rollback()
        finally:
            await session.close()
            self._session = None

    async def commit(self) -> None:
        session = self._require_session()
        await session.commit()
        self._committed = True

    async def flush(self) -> None:
        session = self._require_session()
        await session.flush()

    async def rollback(self) -> None:
        session = self._require_session()
        await session.rollback()
        self._committed = False

    def _require_session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("unit of work must be entered before use")
        return self._session
