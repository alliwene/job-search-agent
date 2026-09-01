"""Operational probes plus authenticated management and service-control routes."""

import hmac
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import JSONResponse, PlainTextResponse

from job_notifier.api.dependencies import (
    current_user,
    get_runtime,
    require_service_permission,
    require_user_permission,
)
from job_notifier.api.runtime import ApiRuntime
from job_notifier.api.schemas import (
    AdminUserCreateRequest,
    AdminUserUpdateRequest,
    DispatchResponse,
    ManualRunRequest,
    ManualRunResponse,
    MeResponse,
    ProfileUpdateResponse,
    ScheduleCreateRequest,
    ScheduleUpdateRequest,
    SearchPreferencesPatch,
    SearchRunResponse,
    UserResponse,
    WebsitesRequest,
)
from job_notifier.auth.models import AuthenticatedPrincipal
from job_notifier.domain.models import (
    CandidateProfile,
    JobPosting,
    JobSearchSchedule,
    SearchPreferences,
)
from job_notifier.personalization.models import PersonalizationRequest, ResumeUpload
from job_notifier.scheduling.models import ScheduleCreate, ScheduleUpdate

router = APIRouter()
Runtime = Annotated[ApiRuntime, Depends(get_runtime)]
CurrentUser = Annotated[AuthenticatedPrincipal, Depends(current_user)]
ProfileReader = Annotated[
    AuthenticatedPrincipal,
    Depends(require_user_permission("profile:read")),
]
ProfileWriter = Annotated[
    AuthenticatedPrincipal,
    Depends(require_user_permission("profile:write")),
]
ScheduleReader = Annotated[
    AuthenticatedPrincipal,
    Depends(require_user_permission("schedules:read")),
]
ScheduleWriter = Annotated[
    AuthenticatedPrincipal,
    Depends(require_user_permission("schedules:write")),
]
RunReader = Annotated[
    AuthenticatedPrincipal,
    Depends(require_user_permission("runs:read")),
]
RunCreator = Annotated[
    AuthenticatedPrincipal,
    Depends(require_user_permission("runs:create")),
]
JobReader = Annotated[
    AuthenticatedPrincipal,
    Depends(require_user_permission("jobs:read")),
]
Administrator = Annotated[
    AuthenticatedPrincipal,
    Depends(require_user_permission("users:admin")),
]
Dispatcher = Annotated[
    AuthenticatedPrincipal,
    Depends(require_service_permission("runs:dispatch")),
]


@router.get("/health/live", include_in_schema=False)
async def liveness() -> dict[str, str]:
    """Confirm only that the API process can serve requests."""
    return {"status": "alive"}


@router.get("/health/ready", include_in_schema=False)
async def readiness(runtime: Runtime) -> Response:
    """Require database access and the exact production Alembic head."""
    if runtime.health is None:
        return JSONResponse(
            content={"status": "not_ready", "database": False, "migrations": False},
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    result = await runtime.health.readiness()
    response_status = status.HTTP_200_OK if result.ready else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(
        content={
            "status": "ready" if result.ready else "not_ready",
            "database": result.database,
            "migrations": result.migrations,
        },
        status_code=response_status,
    )


@router.get("/metrics", include_in_schema=False, response_class=PlainTextResponse)
async def metrics(
    runtime: Runtime,
    authorization: Annotated[str | None, Header()] = None,
) -> PlainTextResponse:
    """Expose aggregate business and cost metrics behind a dedicated bearer secret."""
    monitoring = runtime.settings.monitoring
    if not monitoring.enabled or monitoring.api_key is None or runtime.metrics is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    scheme, _, supplied = (authorization or "").partition(" ")
    expected = monitoring.api_key.get_secret_value()
    if scheme.lower() != "bearer" or not hmac.compare_digest(supplied, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or missing monitoring token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return PlainTextResponse(
        await runtime.metrics.render(),
        media_type="text/plain; version=0.0.4",
    )


@router.get("/me", response_model=MeResponse)
async def get_me(principal: CurrentUser, runtime: Runtime) -> MeResponse:
    """Return the active internal owner resolved from the external subject."""
    user_id = _user_id(principal)
    user = await runtime.management.get_user(user_id=user_id)
    return MeResponse(
        user_id=user.id,
        is_active=user.is_active,
        permissions=tuple(sorted(principal.permissions)),
    )


@router.post("/me/resume", response_model=ProfileUpdateResponse)
async def upload_resume(
    principal: ProfileWriter,
    runtime: Runtime,
    file: Annotated[UploadFile, File(...)],
) -> ProfileUpdateResponse:
    """Ingest one bounded resume without persisting upload bytes."""
    content = await file.read(runtime.settings.personalization.max_resume_bytes + 1)
    if len(content) > runtime.settings.personalization.max_resume_bytes:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="file too large")
    if not file.filename:
        raise HTTPException(status_code=422, detail="resume filename is required")
    async with runtime.personalization_factory() as service:
        result = await service.personalize(
            PersonalizationRequest(
                user_id=_user_id(principal),
                resume=ResumeUpload(
                    filename=file.filename,
                    content=content,
                    content_type=file.content_type,
                ),
            )
        )
    return ProfileUpdateResponse(
        profile=result.profile,
        search_preferences=result.search_preferences,
        processed_source_ids=result.processed_source_ids,
        reused_source_ids=result.reused_source_ids,
        profile_version_created=result.profile_version_created,
        warnings=result.warnings,
    )


@router.post("/me/websites", response_model=ProfileUpdateResponse)
async def upload_websites(
    request: WebsitesRequest,
    principal: ProfileWriter,
    runtime: Runtime,
) -> ProfileUpdateResponse:
    """Refresh approved profile website sources through the personalization boundary."""
    async with runtime.personalization_factory() as service:
        result = await service.personalize(
            PersonalizationRequest(
                user_id=_user_id(principal),
                website_urls=request.website_urls,
            )
        )
    return ProfileUpdateResponse(
        profile=result.profile,
        search_preferences=result.search_preferences,
        processed_source_ids=result.processed_source_ids,
        reused_source_ids=result.reused_source_ids,
        profile_version_created=result.profile_version_created,
        warnings=result.warnings,
    )


@router.get("/me/profile", response_model=CandidateProfile)
async def get_profile(principal: ProfileReader, runtime: Runtime) -> CandidateProfile:
    """Return only the caller's latest immutable profile version."""
    return await runtime.management.get_profile(user_id=_user_id(principal))


@router.get("/me/preferences", response_model=SearchPreferences)
async def get_preferences(principal: ProfileReader, runtime: Runtime) -> SearchPreferences:
    """Return the caller's current explicit search preferences."""
    return await runtime.management.get_preferences(user_id=_user_id(principal))


@router.put("/me/preferences", response_model=SearchPreferences)
async def put_preferences(
    preferences: SearchPreferences,
    principal: ProfileWriter,
    runtime: Runtime,
) -> SearchPreferences:
    """Replace the caller's explicit next-role preferences."""
    return await runtime.management.put_preferences(
        user_id=_user_id(principal),
        preferences=preferences,
    )


@router.patch("/me/preferences", response_model=SearchPreferences)
async def patch_preferences(
    patch: SearchPreferencesPatch,
    principal: ProfileWriter,
    runtime: Runtime,
) -> SearchPreferences:
    """Merge explicitly supplied fields into the caller's current preferences."""
    return await runtime.management.patch_preferences(
        user_id=_user_id(principal),
        changes=patch.changes(),
    )


@router.post(
    "/me/schedules",
    response_model=JobSearchSchedule,
    status_code=status.HTTP_201_CREATED,
)
async def create_schedule(
    request: ScheduleCreateRequest,
    principal: ScheduleWriter,
    runtime: Runtime,
) -> JobSearchSchedule:
    """Create a schedule owned by the authenticated internal user."""
    return await runtime.schedules.create(
        user_id=_user_id(principal),
        values=ScheduleCreate(**request.model_dump()),
    )


@router.get("/me/schedules", response_model=list[JobSearchSchedule])
async def list_schedules(
    principal: ScheduleReader,
    runtime: Runtime,
) -> list[JobSearchSchedule]:
    """List only schedules owned by the authenticated internal user."""
    schedules = await runtime.schedules.list_for_user(user_id=_user_id(principal))
    return list(schedules)


@router.patch("/me/schedules/{schedule_id}", response_model=JobSearchSchedule)
async def update_schedule(
    schedule_id: UUID,
    request: ScheduleUpdateRequest,
    principal: ScheduleWriter,
    runtime: Runtime,
) -> JobSearchSchedule:
    """Patch one caller-owned schedule without accepting a user id from the client."""
    return await runtime.schedules.update(
        user_id=_user_id(principal),
        schedule_id=schedule_id,
        values=ScheduleUpdate(**request.model_dump()),
    )


@router.delete(
    "/me/schedules/{schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_schedule(
    schedule_id: UUID,
    principal: ScheduleWriter,
    runtime: Runtime,
) -> Response:
    """Delete future scheduling state while retaining historical runs."""
    await runtime.schedules.delete(
        user_id=_user_id(principal),
        schedule_id=schedule_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/me/search", response_model=ManualRunResponse)
async def run_search(
    principal: RunCreator,
    runtime: Runtime,
    request: ManualRunRequest | None = None,
) -> ManualRunResponse:
    """Invoke the same graph used by the scheduler for the authenticated owner."""
    del request
    result = await runtime.manual_runs.run_now(user_id=_user_id(principal))
    workflow_status = result.state.get("status", "unknown")
    value = getattr(workflow_status, "value", workflow_status)
    return ManualRunResponse(search_run_id=result.search_run_id, status=str(value))


@router.get("/me/runs", response_model=list[SearchRunResponse])
async def list_runs(
    principal: RunReader,
    runtime: Runtime,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[SearchRunResponse]:
    """List the caller's recent search runs."""
    runs = await runtime.management.list_runs(user_id=_user_id(principal), limit=limit)
    return [SearchRunResponse.from_domain(run) for run in runs]


@router.get("/me/runs/{run_id}", response_model=SearchRunResponse)
async def get_run(
    run_id: UUID,
    principal: RunReader,
    runtime: Runtime,
) -> SearchRunResponse:
    """Return a run only through its owner-scoped lookup."""
    run = await runtime.management.get_run(user_id=_user_id(principal), run_id=run_id)
    return SearchRunResponse.from_domain(run)


@router.get("/me/jobs", response_model=list[JobPosting])
async def list_jobs(
    principal: JobReader,
    runtime: Runtime,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[JobPosting]:
    """List the caller's recently discovered canonical jobs."""
    jobs = await runtime.management.list_jobs(
        user_id=_user_id(principal),
        days=days,
        limit=limit,
    )
    return list(jobs)


@router.get("/me/jobs/{job_id}", response_model=JobPosting)
async def get_job(job_id: UUID, principal: JobReader, runtime: Runtime) -> JobPosting:
    """Return a job only when the caller has discovery history for it."""
    return await runtime.management.get_job(user_id=_user_id(principal), job_id=job_id)


@router.post(
    "/admin/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_user(
    request: AdminUserCreateRequest,
    principal: Administrator,
    runtime: Runtime,
) -> UserResponse:
    """Pre-provision an invite-only subject from the configured issuer."""
    del principal
    user = await runtime.identities.provision(
        issuer=runtime.settings.auth.issuer,
        subject=request.subject,
        is_active=request.is_active,
    )
    return UserResponse(**user.model_dump())


@router.patch("/admin/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: UUID,
    request: AdminUserUpdateRequest,
    principal: Administrator,
    runtime: Runtime,
) -> UserResponse:
    """Activate or deactivate a local account and its scheduled processing."""
    del principal
    user = await runtime.management.set_user_active(
        user_id=user_id,
        is_active=request.is_active,
    )
    return UserResponse(**user.model_dump())


@router.post("/internal/dispatch", response_model=DispatchResponse)
async def dispatch_due(principal: Dispatcher, runtime: Runtime) -> DispatchResponse:
    """Optionally dispatch through a narrowly authorized M2M identity."""
    del principal
    result = await runtime.dispatcher.dispatch_due()
    return DispatchResponse(
        started_at=result.started_at,
        completed_at=result.completed_at,
        claimed_count=result.claimed_count,
        succeeded_count=result.succeeded_count,
        failed_count=result.failed_count,
    )


def _user_id(principal: AuthenticatedPrincipal) -> UUID:
    if principal.user_id is None:
        raise RuntimeError("resolved user principal is missing its internal user id")
    return principal.user_id


__all__ = ["router"]
