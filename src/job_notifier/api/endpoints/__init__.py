"""HTTP endpoint modules."""

from fastapi import APIRouter

from job_notifier.api.endpoints.jobs.get_job import router as get_job_router
from job_notifier.api.endpoints.jobs.list_jobs import router as list_jobs_router
from job_notifier.api.endpoints.operations.liveness import router as liveness_router
from job_notifier.api.endpoints.operations.metrics import router as metrics_router
from job_notifier.api.endpoints.operations.readiness import router as readiness_router
from job_notifier.api.endpoints.preferences.get_preferences import (
    router as get_preferences_router,
)
from job_notifier.api.endpoints.preferences.patch_preferences import (
    router as patch_preferences_router,
)
from job_notifier.api.endpoints.preferences.put_preferences import (
    router as put_preferences_router,
)
from job_notifier.api.endpoints.profiles.get_profile import router as get_profile_router
from job_notifier.api.endpoints.profiles.upload_resume import router as upload_resume_router
from job_notifier.api.endpoints.profiles.upload_websites import router as upload_websites_router
from job_notifier.api.endpoints.runs.dispatch_due import router as dispatch_due_router
from job_notifier.api.endpoints.runs.get_run import router as get_run_router
from job_notifier.api.endpoints.runs.list_runs import router as list_runs_router
from job_notifier.api.endpoints.runs.run_search import router as run_search_router
from job_notifier.api.endpoints.schedules.create_schedule import router as create_schedule_router
from job_notifier.api.endpoints.schedules.delete_schedule import router as delete_schedule_router
from job_notifier.api.endpoints.schedules.list_schedules import router as list_schedules_router
from job_notifier.api.endpoints.schedules.update_schedule import router as update_schedule_router
from job_notifier.api.endpoints.users.create_user import router as create_user_router
from job_notifier.api.endpoints.users.get_me import router as get_me_router
from job_notifier.api.endpoints.users.update_user import router as update_user_router

router = APIRouter()
for endpoint_router in (
    liveness_router,
    readiness_router,
    metrics_router,
    get_me_router,
    upload_resume_router,
    upload_websites_router,
    get_profile_router,
    get_preferences_router,
    put_preferences_router,
    patch_preferences_router,
    create_schedule_router,
    list_schedules_router,
    update_schedule_router,
    delete_schedule_router,
    run_search_router,
    list_runs_router,
    get_run_router,
    list_jobs_router,
    get_job_router,
    create_user_router,
    update_user_router,
    dispatch_due_router,
):
    router.include_router(endpoint_router)

__all__ = ["router"]
