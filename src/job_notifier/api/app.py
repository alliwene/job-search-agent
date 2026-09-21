"""FastAPI management application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from job_notifier.api.endpoints import router
from job_notifier.api.errors import register_exception_handlers
from job_notifier.api.runtime import ApiRuntime, create_api_runtime
from job_notifier.config import Settings, get_settings


def create_app(
    *,
    settings: Settings | None = None,
    runtime: ApiRuntime | None = None,
) -> FastAPI:
    """Create a fail-closed management API with explicit resource ownership."""
    selected_settings = settings or get_settings()
    selected_runtime = runtime or create_api_runtime(selected_settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.runtime = selected_runtime
        try:
            yield
        finally:
            await selected_runtime.close()

    application = FastAPI(
        title="Job Notifier Management API",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.runtime = selected_runtime
    application.include_router(router)
    register_exception_handlers(application)

    return application
