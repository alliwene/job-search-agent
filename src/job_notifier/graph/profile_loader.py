"""SQL-backed profile snapshot loader for graph runtime composition."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from job_notifier.domain.jobs import SearchPreferences
from job_notifier.domain.unit_of_work import ProfileLoaderUnitOfWork
from job_notifier.exceptions import EntityNotFoundError
from job_notifier.persistence.database import Database
from job_notifier.persistence.unit_of_work import SqlAlchemyUnitOfWork

from .context import ProfileSnapshot

UnitOfWorkFactory = Callable[[], ProfileLoaderUnitOfWork]


def create_profile_loader(
    database: Database,
    *,
    historical_job_lookback_days: int = 365,
    max_historical_jobs: int = 10_000,
) -> "SqlAlchemyProfileLoader":
    """Compose the graph profile loader from the process database owner."""
    return SqlAlchemyProfileLoader(
        unit_of_work_factory=lambda: SqlAlchemyUnitOfWork(database.session_factory),
        historical_job_lookback_days=historical_job_lookback_days,
        max_historical_jobs=max_historical_jobs,
    )


class SqlAlchemyProfileLoader:
    """Resolve current profile inputs and a bounded deduplication history."""

    def __init__(
        self,
        *,
        unit_of_work_factory: UnitOfWorkFactory,
        historical_job_lookback_days: int = 365,
        max_historical_jobs: int = 10_000,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if historical_job_lookback_days < 1:
            raise ValueError("historical_job_lookback_days must be positive")
        if max_historical_jobs < 1:
            raise ValueError("max_historical_jobs must be positive")
        self._unit_of_work_factory = unit_of_work_factory
        self._historical_job_lookback_days = historical_job_lookback_days
        self._max_historical_jobs = max_historical_jobs
        self._clock = clock or (lambda: datetime.now(UTC))

    async def load(self, *, user_id: UUID) -> ProfileSnapshot:
        """Load one active user's newest profile and current explicit preferences."""
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("profile-loader clock must return a timezone-aware datetime")
        async with self._unit_of_work_factory() as unit_of_work:
            user = await unit_of_work.users.get(user_id)
            if user is None:
                raise EntityNotFoundError("graph user does not exist")
            if not user.is_active:
                raise EntityNotFoundError("graph user is inactive")
            profile = await unit_of_work.profiles.get_latest_for_user(user_id=user_id)
            if profile is None:
                raise EntityNotFoundError("current candidate profile does not exist")
            preferences = await unit_of_work.search_preferences.get(
                user_id=user_id,
                profile_id=profile.profile_id,
            )
            historical_jobs = await unit_of_work.jobs.list_discovered_since(
                user_id=user_id,
                discovered_since=now - timedelta(days=self._historical_job_lookback_days),
                limit=self._max_historical_jobs,
            )
        return ProfileSnapshot(
            profile=profile,
            preferences=preferences or SearchPreferences(),
            historical_jobs=tuple(historical_jobs),
        )
