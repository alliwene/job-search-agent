"""Composition and resource ownership for the FastAPI management process."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from job_notifier.api.use_cases import ApiUseCases
from job_notifier.application import (
    CreateSchedule,
    CreateUser,
    DeleteSchedule,
    DispatchDue,
    GetJob,
    GetMe,
    GetPreferences,
    GetProfile,
    GetRun,
    ListJobs,
    ListRuns,
    ListSchedules,
    Liveness,
    Metrics,
    PatchPreferences,
    PutPreferences,
    Readiness,
    RunSearch,
    UpdateSchedule,
    UpdateUser,
    UploadResume,
    UploadWebsites,
)
from job_notifier.auth.service import IdentityService
from job_notifier.auth.verifier import (
    AccessTokenVerifier,
    Auth0AccessTokenVerifier,
    DisabledAccessTokenVerifier,
    JwksKeyResolver,
)
from job_notifier.config import Settings
from job_notifier.observability.operations import (
    DatabaseHealthService,
    PrometheusMetricsService,
)
from job_notifier.persistence.database import Database
from job_notifier.persistence.unit_of_work import SqlAlchemyUnitOfWork
from job_notifier.personalization.factory import create_personalization_service
from job_notifier.scheduling.dispatcher import DueScheduleDispatcher
from job_notifier.scheduling.executor import create_search_run_executor
from job_notifier.scheduling.manual import ManualRunService
from job_notifier.scheduling.ports import SearchRunExecutor
from job_notifier.scheduling.service import ScheduleService

CloseCallback = Callable[[], Awaitable[None]]


@dataclass(slots=True)
class ApiRuntime:
    """Application services stored in app state, with one explicit close boundary."""

    verifier: AccessTokenVerifier
    identities: IdentityService
    use_cases: ApiUseCases
    close_callback: CloseCallback | None = None

    async def close(self) -> None:
        """Release only resources owned by this runtime."""
        if self.close_callback is not None:
            await self.close_callback()


def create_api_runtime(settings: Settings) -> ApiRuntime:
    """Compose production API services without placing auth in worker code paths."""
    database = Database(settings.database)

    def unit_of_work_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(database.session_factory)

    jwks_client: httpx.AsyncClient | None = None
    if settings.auth.required:
        jwks_client = httpx.AsyncClient(timeout=settings.auth.jwks_timeout_seconds)
        verifier: AccessTokenVerifier = Auth0AccessTokenVerifier(
            settings=settings.auth,
            keys=JwksKeyResolver(
                client=jwks_client,
                jwks_url=settings.auth.jwks_url,
                algorithm=settings.auth.algorithm,
                ttl_seconds=settings.auth.jwks_cache_ttl_seconds,
                max_keys=settings.auth.jwks_max_keys,
                max_response_bytes=settings.auth.jwks_max_response_bytes,
            ),
        )
    else:
        verifier = DisabledAccessTokenVerifier()

    executor = create_search_run_executor(settings=settings, database=database)
    identities = IdentityService(
        unit_of_work_factory=unit_of_work_factory,
        provider=settings.auth.provider,
        auto_provision_users=settings.auth.auto_provision_users,
    )
    schedules = ScheduleService(unit_of_work_factory=unit_of_work_factory)
    manual_runs = ManualRunService(executor=executor)
    dispatcher = DueScheduleDispatcher(
        schedules=schedules,
        executor=executor,
        batch_size=settings.scheduling.batch_size,
        max_concurrency=settings.scheduling.max_concurrency,
        run_timeout_seconds=settings.scheduling.run_timeout_seconds,
        claim_lease_seconds=settings.scheduling.claim_lease_seconds,
    )

    async def close() -> None:
        try:
            _close_executor(executor)
        finally:
            try:
                if jwks_client is not None:
                    await jwks_client.aclose()
            finally:
                await database.dispose()

    def personalization_factory():
        return create_personalization_service(settings=settings, database=database)

    health = DatabaseHealthService(
        database,
        timeout_seconds=settings.server.healthcheck_timeout_seconds,
    )
    metrics = PrometheusMetricsService(
        database,
        lookback_days=settings.monitoring.lookback_days,
    )
    monitoring_api_key = (
        settings.monitoring.api_key.get_secret_value()
        if settings.monitoring.api_key is not None
        else None
    )

    return ApiRuntime(
        verifier=verifier,
        identities=identities,
        use_cases=ApiUseCases(
            create_user=CreateUser(identities, settings.auth.issuer),
            get_me=GetMe(unit_of_work_factory),
            update_user=UpdateUser(unit_of_work_factory),
            get_profile=GetProfile(unit_of_work_factory),
            upload_resume=UploadResume(
                personalization_factory,
                settings.personalization.max_resume_bytes,
            ),
            upload_websites=UploadWebsites(personalization_factory),
            get_preferences=GetPreferences(unit_of_work_factory),
            put_preferences=PutPreferences(unit_of_work_factory),
            patch_preferences=PatchPreferences(unit_of_work_factory),
            get_run=GetRun(unit_of_work_factory),
            list_runs=ListRuns(unit_of_work_factory),
            run_search=RunSearch(manual_runs),
            dispatch_due=DispatchDue(dispatcher),
            get_job=GetJob(unit_of_work_factory),
            list_jobs=ListJobs(unit_of_work_factory),
            create_schedule=CreateSchedule(schedules),
            list_schedules=ListSchedules(schedules),
            update_schedule=UpdateSchedule(schedules),
            delete_schedule=DeleteSchedule(schedules),
            liveness=Liveness(),
            readiness=Readiness(health),
            metrics=Metrics(
                enabled=settings.monitoring.enabled,
                api_key=monitoring_api_key,
                reader=metrics,
            ),
        ),
        close_callback=close,
    )


def _close_executor(executor: SearchRunExecutor) -> None:
    close = getattr(executor, "close", None)
    if callable(close):
        close()
