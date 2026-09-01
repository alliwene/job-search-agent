"""FastAPI management application factory."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from job_notifier.api.routes import router
from job_notifier.api.runtime import ApiRuntime, create_api_runtime
from job_notifier.auth.exceptions import AuthenticationError, AuthorizationError
from job_notifier.config import Settings, get_settings
from job_notifier.exceptions import (
    ConfigurationError,
    EntityNotFoundError,
    InvalidPreferenceUpdateError,
)
from job_notifier.personalization.exceptions import PersonalizationError, ProfileExtractionError

logger = logging.getLogger(__name__)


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

    @application.exception_handler(AuthenticationError)
    async def authentication_error(
        request: Request,
        error: AuthenticationError,
    ) -> JSONResponse:
        del request, error
        return JSONResponse(
            status_code=401,
            content={"detail": "invalid or missing access token"},
            headers={"WWW-Authenticate": "Bearer"},
        )

    @application.exception_handler(AuthorizationError)
    async def authorization_error(
        request: Request,
        error: AuthorizationError,
    ) -> JSONResponse:
        del request, error
        return JSONResponse(status_code=403, content={"detail": "forbidden"})

    @application.exception_handler(EntityNotFoundError)
    async def not_found_error(
        request: Request,
        error: EntityNotFoundError,
    ) -> JSONResponse:
        del request, error
        return JSONResponse(status_code=404, content={"detail": "resource not found"})

    @application.exception_handler(ConfigurationError)
    async def configuration_error(
        request: Request,
        error: ConfigurationError,
    ) -> JSONResponse:
        logger.error(
            "request_configuration_error: %s",
            error,
            extra={
                "operation": "http_request",
                "status": "unavailable",
                "path": request.url.path,
            },
        )
        return JSONResponse(
            status_code=503,
            content={"detail": "service configuration unavailable"},
        )

    @application.exception_handler(InvalidPreferenceUpdateError)
    async def invalid_preference_update(
        request: Request,
        error: InvalidPreferenceUpdateError,
    ) -> JSONResponse:
        del request, error
        return JSONResponse(
            status_code=422,
            content={"detail": "preference update is invalid"},
        )

    @application.exception_handler(PersonalizationError)
    async def personalization_error(
        request: Request,
        error: PersonalizationError,
    ) -> JSONResponse:
        del request, error
        return JSONResponse(status_code=422, content={"detail": "profile update failed"})

    @application.exception_handler(ProfileExtractionError)
    async def profile_extraction_error(
        request: Request,
        error: ProfileExtractionError,
    ) -> JSONResponse:
        logger.warning(
            "profile_extraction_error: code=%s origin=%s retryable=%s",
            error.error_code,
            error.error_origin,
            error.retryable,
            extra={
                "operation": "http_request",
                "status": "failed",
                "path": request.url.path,
                "error_code": error.error_code,
                "error_origin": error.error_origin,
                "retryable": error.retryable,
                "model": error.model_name,
            },
        )
        return JSONResponse(
            status_code=error.http_status_code,
            content=error.public_payload(),
        )

    return application


__all__ = ["create_app"]
