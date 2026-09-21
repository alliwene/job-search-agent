"""Narrow transaction contracts grouped by use-case ownership."""

from types import TracebackType
from typing import Protocol, Self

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
from job_notifier.domain.users import UserIdentityRepository, UserRepository


class Transaction(Protocol):
    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...

    async def commit(self) -> None: ...

    async def flush(self) -> None: ...

    async def rollback(self) -> None: ...


class UserUnitOfWork(Transaction, Protocol):
    users: UserRepository
    user_identities: UserIdentityRepository


class ProfileUnitOfWork(Transaction, Protocol):
    users: UserRepository
    profile_sources: ProfileSourceRepository
    profiles: CandidateProfileRepository
    search_preferences: SearchPreferencesRepository


class ProfileReaderUnitOfWork(Transaction, Protocol):
    profiles: CandidateProfileRepository
    search_preferences: SearchPreferencesRepository


class JobReaderUnitOfWork(Transaction, Protocol):
    jobs: JobRepository


class RunReaderUnitOfWork(Transaction, Protocol):
    search_runs: SearchRunRepository


class ProfileLoaderUnitOfWork(ProfileReaderUnitOfWork, JobReaderUnitOfWork, Protocol):
    users: UserRepository


class ScheduleUnitOfWork(Transaction, Protocol):
    users: UserRepository
    profiles: CandidateProfileRepository
    schedules: ScheduleRepository
    search_runs: SearchRunRepository


class NotificationUnitOfWork(Transaction, Protocol):
    search_runs: SearchRunRepository
    search_preferences: SearchPreferencesRepository


class HistoryUnitOfWork(Transaction, Protocol):
    users: UserRepository
    profiles: CandidateProfileRepository
    search_runs: SearchRunRepository
    search_queries: SearchQueryRepository
    provider_runs: SearchProviderRunRepository
    jobs: JobRepository
    job_observations: JobObservationRepository
    filter_results: JobFilterResultRepository
    evaluations: JobEvaluationRepository
    notifications: NotificationRepository
