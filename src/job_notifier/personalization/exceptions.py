"""Expected failures at personalization boundaries."""

from typing import Literal

from job_notifier.exceptions import JobNotifierError

type ProfileExtractionErrorCode = Literal[
    "empty_source_text",
    "no_material_facts",
    "provider_api_error",
    "provider_connection_error",
    "provider_rate_limited",
    "provider_timeout",
    "structured_output_invalid",
]
type ProfileExtractionErrorOrigin = Literal[
    "llm_provider",
    "llm_response_parsing",
    "llm_response_validation",
    "source_validation",
]


class PersonalizationError(JobNotifierError):
    """Base class for profile-source processing failures."""


class ResumeParseError(PersonalizationError):
    """Raised when an uploaded resume cannot be safely converted to text."""


class WebsiteFetchError(PersonalizationError):
    """Raised when a website cannot be safely fetched or parsed."""


class ProfileExtractionError(PersonalizationError):
    """A safe, classified profile-extraction failure for HTTP and trace boundaries."""

    def __init__(
        self,
        message: str,
        *,
        error_code: ProfileExtractionErrorCode,
        error_origin: ProfileExtractionErrorOrigin,
        detail: str,
        model_name: str | None,
        retryable: bool,
        cause_type: str | None,
        http_status_code: int,
        provider_status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.error_origin = error_origin
        self.detail = detail
        self.model_name = model_name
        self.retryable = retryable
        self.cause_type = cause_type
        self.http_status_code = http_status_code
        self.provider_status_code = provider_status_code

    def public_payload(self) -> dict[str, object]:
        """Return actionable fields that are safe to expose to an API caller."""
        return {
            "detail": self.detail,
            "error_code": self.error_code,
            "error_origin": self.error_origin,
            "retryable": self.retryable,
        }


class ProfileMergeError(PersonalizationError):
    """Raised when active sources cannot form a candidate profile."""
