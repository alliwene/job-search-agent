"""Use cases composed once for the HTTP process."""

from dataclasses import dataclass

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


@dataclass(slots=True)
class ApiUseCases:
    """Ready-to-execute operations exposed to transport adapters."""

    create_user: CreateUser
    get_me: GetMe
    update_user: UpdateUser
    get_profile: GetProfile
    upload_resume: UploadResume
    upload_websites: UploadWebsites
    get_preferences: GetPreferences
    put_preferences: PutPreferences
    patch_preferences: PatchPreferences
    get_run: GetRun
    list_runs: ListRuns
    run_search: RunSearch
    dispatch_due: DispatchDue
    get_job: GetJob
    list_jobs: ListJobs
    create_schedule: CreateSchedule
    list_schedules: ListSchedules
    update_schedule: UpdateSchedule
    delete_schedule: DeleteSchedule
    liveness: Liveness
    readiness: Readiness
    metrics: Metrics
