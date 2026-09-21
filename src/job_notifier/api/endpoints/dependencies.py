"""Typed authentication and use-case dependencies for endpoint adapters."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends

from job_notifier.api.dependencies import (
    current_user,
    get_runtime,
    require_service_permission,
    require_user_permission,
)
from job_notifier.api.runtime import ApiRuntime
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
from job_notifier.domain.users import AuthenticatedPrincipal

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


def _use_case[UseCaseT](
    accessor: Callable[[ApiUseCases], UseCaseT],
) -> Callable[..., UseCaseT]:
    def dependency(runtime: Runtime) -> UseCaseT:
        return accessor(runtime.use_cases)

    return dependency


CreateUserUseCase = Annotated[CreateUser, Depends(_use_case(lambda cases: cases.create_user))]
GetMeUseCase = Annotated[GetMe, Depends(_use_case(lambda cases: cases.get_me))]
UpdateUserUseCase = Annotated[UpdateUser, Depends(_use_case(lambda cases: cases.update_user))]
GetProfileUseCase = Annotated[GetProfile, Depends(_use_case(lambda cases: cases.get_profile))]
UploadResumeUseCase = Annotated[
    UploadResume,
    Depends(_use_case(lambda cases: cases.upload_resume)),
]
UploadWebsitesUseCase = Annotated[
    UploadWebsites,
    Depends(_use_case(lambda cases: cases.upload_websites)),
]
GetPreferencesUseCase = Annotated[
    GetPreferences,
    Depends(_use_case(lambda cases: cases.get_preferences)),
]
PutPreferencesUseCase = Annotated[
    PutPreferences,
    Depends(_use_case(lambda cases: cases.put_preferences)),
]
PatchPreferencesUseCase = Annotated[
    PatchPreferences,
    Depends(_use_case(lambda cases: cases.patch_preferences)),
]
GetRunUseCase = Annotated[GetRun, Depends(_use_case(lambda cases: cases.get_run))]
ListRunsUseCase = Annotated[ListRuns, Depends(_use_case(lambda cases: cases.list_runs))]
RunSearchUseCase = Annotated[RunSearch, Depends(_use_case(lambda cases: cases.run_search))]
DispatchDueUseCase = Annotated[
    DispatchDue,
    Depends(_use_case(lambda cases: cases.dispatch_due)),
]
GetJobUseCase = Annotated[GetJob, Depends(_use_case(lambda cases: cases.get_job))]
ListJobsUseCase = Annotated[ListJobs, Depends(_use_case(lambda cases: cases.list_jobs))]
CreateScheduleUseCase = Annotated[
    CreateSchedule,
    Depends(_use_case(lambda cases: cases.create_schedule)),
]
ListSchedulesUseCase = Annotated[
    ListSchedules,
    Depends(_use_case(lambda cases: cases.list_schedules)),
]
UpdateScheduleUseCase = Annotated[
    UpdateSchedule,
    Depends(_use_case(lambda cases: cases.update_schedule)),
]
DeleteScheduleUseCase = Annotated[
    DeleteSchedule,
    Depends(_use_case(lambda cases: cases.delete_schedule)),
]
LivenessUseCase = Annotated[Liveness, Depends(_use_case(lambda cases: cases.liveness))]
ReadinessUseCase = Annotated[Readiness, Depends(_use_case(lambda cases: cases.readiness))]
MetricsUseCase = Annotated[Metrics, Depends(_use_case(lambda cases: cases.metrics))]
