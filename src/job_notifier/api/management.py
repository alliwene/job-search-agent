"""Owner-scoped management and history application queries."""

from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import ValidationError

from job_notifier.domain.models import (
    CandidateProfile,
    JobPosting,
    SearchPreferences,
    SearchRun,
    User,
)
from job_notifier.exceptions import EntityNotFoundError, InvalidPreferenceUpdateError
from job_notifier.persistence.unit_of_work import UnitOfWork

UnitOfWorkFactory = Callable[[], UnitOfWork]


class ManagementService:
    """Read and update management data through mandatory owner-scoped repositories."""

    def __init__(self, *, unit_of_work_factory: UnitOfWorkFactory) -> None:
        self._unit_of_work_factory = unit_of_work_factory

    async def get_user(self, *, user_id: UUID) -> User:
        async with self._unit_of_work_factory() as unit_of_work:
            user = await unit_of_work.users.get(user_id)
        if user is None:
            raise EntityNotFoundError("user does not exist")
        return user

    async def get_profile(self, *, user_id: UUID) -> CandidateProfile:
        async with self._unit_of_work_factory() as unit_of_work:
            profile = await unit_of_work.profiles.get_latest_for_user(user_id=user_id)
        if profile is None:
            raise EntityNotFoundError("profile does not exist")
        return profile

    async def put_preferences(
        self,
        *,
        user_id: UUID,
        preferences: SearchPreferences,
    ) -> SearchPreferences:
        async with self._unit_of_work_factory() as unit_of_work:
            profile = await unit_of_work.profiles.get_latest_for_user(user_id=user_id)
            if profile is None:
                raise EntityNotFoundError("profile does not exist")
            await unit_of_work.search_preferences.put(
                user_id=user_id,
                profile_id=profile.profile_id,
                preferences=preferences,
            )
            await unit_of_work.commit()
        return preferences

    async def get_preferences(self, *, user_id: UUID) -> SearchPreferences:
        """Return the caller's current preferences or the effective defaults."""
        async with self._unit_of_work_factory() as unit_of_work:
            profile = await unit_of_work.profiles.get_latest_for_user(user_id=user_id)
            if profile is None:
                raise EntityNotFoundError("profile does not exist")
            preferences = await unit_of_work.search_preferences.get(
                user_id=user_id,
                profile_id=profile.profile_id,
            )
        return preferences or SearchPreferences()

    async def patch_preferences(
        self,
        *,
        user_id: UUID,
        changes: Mapping[str, object],
    ) -> SearchPreferences:
        """Merge explicit fields into the caller's current preferences."""
        async with self._unit_of_work_factory() as unit_of_work:
            profile = await unit_of_work.profiles.get_latest_for_user(user_id=user_id)
            if profile is None:
                raise EntityNotFoundError("profile does not exist")
            current = (
                await unit_of_work.search_preferences.get(
                    user_id=user_id,
                    profile_id=profile.profile_id,
                )
                or SearchPreferences()
            )
            values = current.model_dump(mode="python")
            values.update(changes)
            try:
                preferences = SearchPreferences.model_validate(values)
            except ValidationError as error:
                raise InvalidPreferenceUpdateError(
                    "preference update does not form a valid preferences document"
                ) from error
            await unit_of_work.search_preferences.put(
                user_id=user_id,
                profile_id=profile.profile_id,
                preferences=preferences,
            )
            await unit_of_work.commit()
        return preferences

    async def list_runs(self, *, user_id: UUID, limit: int) -> Sequence[SearchRun]:
        async with self._unit_of_work_factory() as unit_of_work:
            runs = await unit_of_work.search_runs.list_recent(user_id=user_id, limit=limit)
        return tuple(runs)

    async def get_run(self, *, user_id: UUID, run_id: UUID) -> SearchRun:
        async with self._unit_of_work_factory() as unit_of_work:
            run = await unit_of_work.search_runs.get(user_id=user_id, run_id=run_id)
        if run is None:
            raise EntityNotFoundError("search run does not exist")
        return run

    async def list_jobs(
        self,
        *,
        user_id: UUID,
        days: int,
        limit: int,
        now: datetime | None = None,
    ) -> Sequence[JobPosting]:
        current_time = now or datetime.now(UTC)
        async with self._unit_of_work_factory() as unit_of_work:
            jobs = await unit_of_work.jobs.list_discovered_since(
                user_id=user_id,
                discovered_since=current_time - timedelta(days=days),
                limit=limit,
            )
        return tuple(jobs)

    async def get_job(self, *, user_id: UUID, job_id: UUID) -> JobPosting:
        async with self._unit_of_work_factory() as unit_of_work:
            job = await unit_of_work.jobs.get(user_id=user_id, job_id=job_id)
        if job is None:
            raise EntityNotFoundError("job does not exist")
        return job

    async def set_user_active(self, *, user_id: UUID, is_active: bool) -> User:
        async with self._unit_of_work_factory() as unit_of_work:
            user = await unit_of_work.users.set_active(user_id, is_active=is_active)
            if user is None:
                raise EntityNotFoundError("user does not exist")
            await unit_of_work.commit()
        return user


__all__ = ["ManagementService"]
