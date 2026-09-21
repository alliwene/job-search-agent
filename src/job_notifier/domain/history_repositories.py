"""Persistence ports for search-run evidence and evaluations."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from job_notifier.domain.history import (
    JobEvaluation,
    JobFilterRecord,
    JobObservation,
    SearchProviderRun,
    SearchQueryRecord,
)
from job_notifier.domain.runs import SearchRun


class SearchRunRepository(Protocol):
    async def add(self, run: SearchRun) -> None: ...

    async def update(self, run: SearchRun) -> SearchRun | None: ...

    async def get(self, *, user_id: UUID, run_id: UUID) -> SearchRun | None: ...

    async def list_recent(self, *, user_id: UUID, limit: int) -> Sequence[SearchRun]: ...


class SearchQueryRepository(Protocol):
    async def add(self, record: SearchQueryRecord) -> None: ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[SearchQueryRecord]: ...


class SearchProviderRunRepository(Protocol):
    async def add(self, provider_run: SearchProviderRun) -> None: ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[SearchProviderRun]: ...


class JobObservationRepository(Protocol):
    async def add(self, observation: JobObservation) -> None: ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobObservation]: ...

    async def list_for_job(
        self,
        *,
        user_id: UUID,
        job_id: UUID,
        limit: int,
    ) -> Sequence[JobObservation]: ...


class JobFilterResultRepository(Protocol):
    async def add(self, record: JobFilterRecord) -> None: ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobFilterRecord]: ...


class JobEvaluationRepository(Protocol):
    async def add(self, evaluation: JobEvaluation) -> None: ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobEvaluation]: ...

    async def list_for_job(
        self,
        *,
        user_id: UUID,
        job_id: UUID,
        limit: int,
    ) -> Sequence[JobEvaluation]: ...

    async def list_selected_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobEvaluation]: ...
