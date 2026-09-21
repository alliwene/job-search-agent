"""HTTP mappings for application and boundary failures."""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from job_notifier.auth.exceptions import AuthenticationError, AuthorizationError
from job_notifier.exceptions import (
    ConfigurationError,
    EntityNotFoundError,
    InvalidPreferenceUpdateError,
    MonitoringAuthenticationError,
    MonitoringNotFoundError,
    ReadinessUnavailableError,
    ResumeFilenameRequiredError,
    ResumeTooLargeError,
)
from job_notifier.personalization.exceptions import PersonalizationError, ProfileExtractionError

logger = logging.getLogger(__name__)


def register_exception_handlers(application: FastAPI) -> None:
    """Register transport-only status and payload mappings."""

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

    @application.exception_handler(MonitoringNotFoundError)
    async def monitoring_not_found(
        request: Request,
        error: MonitoringNotFoundError,
    ) -> JSONResponse:
        del request, error
        return JSONResponse(status_code=404, content={"detail": "not found"})

    @application.exception_handler(MonitoringAuthenticationError)
    async def monitoring_authentication_error(
        request: Request,
        error: MonitoringAuthenticationError,
    ) -> JSONResponse:
        del request, error
        return JSONResponse(
            status_code=401,
            content={"detail": "invalid or missing monitoring token"},
            headers={"WWW-Authenticate": "Bearer"},
        )

    @application.exception_handler(ReadinessUnavailableError)
    async def readiness_unavailable(
        request: Request,
        error: ReadinessUnavailableError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "database": error.database,
                "migrations": error.migrations,
            },
        )

    @application.exception_handler(ResumeTooLargeError)
    async def resume_too_large(
        request: Request,
        error: ResumeTooLargeError,
    ) -> JSONResponse:
        del request, error
        return JSONResponse(status_code=413, content={"detail": "file too large"})

    @application.exception_handler(ResumeFilenameRequiredError)
    async def resume_filename_required(
        request: Request,
        error: ResumeFilenameRequiredError,
    ) -> JSONResponse:
        del request, error
        return JSONResponse(status_code=422, content={"detail": "resume filename is required"})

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
