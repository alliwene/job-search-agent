"""Structured professional-fact extraction behind a provider-neutral protocol."""

from typing import Literal, Protocol

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    OpenAIError,
    RateLimitError,
)

from job_notifier.domain.models import ExtractedResumeProfile, ExtractedWebsiteProfile
from job_notifier.observability.decorators import trace_boundary
from job_notifier.observability.privacy import (
    safe_profile_extraction_error,
    safe_profile_extraction_inputs,
    safe_profile_extraction_output,
)
from job_notifier.observability.usage import record_openai_response_usage
from job_notifier.personalization.exceptions import ProfileExtractionError
from job_notifier.personalization.prompts import (
    EXTRACT_RESUME_PROMPT,
    EXTRACT_RESUME_PROMPT_VERSION,
    EXTRACT_WEBSITE_PROMPT,
    EXTRACT_WEBSITE_PROMPT_VERSION,
)

OPENAI_PROFILE_EXTRACTOR_VERSION = "openai_responses_structured_v1"
type _ProfileSourceKind = Literal["resume", "website"]


class ProfileExtractor(Protocol):
    """Extract validated facts without exposing an LLM provider to the service layer."""

    @property
    def extractor_version(self) -> str:
        """Return a stable implementation/pipeline version."""
        ...

    @property
    def model_name(self) -> str:
        """Return the persisted provider model identifier."""
        ...

    async def extract_resume(self, text: str) -> ExtractedResumeProfile:
        """Extract explicit professional facts from clean resume text."""
        ...

    async def extract_website(self, text: str) -> ExtractedWebsiteProfile:
        """Extract explicit professional facts from clean website text."""
        ...


class OpenAIProfileExtractor:
    """OpenAI Responses API adapter using Pydantic Structured Outputs."""

    def __init__(
        self,
        *,
        client: AsyncOpenAI,
        model_name: str,
        temperature: float = 0.0,
        max_output_tokens: int = 4_096,
    ) -> None:
        if not model_name.strip():
            raise ValueError("a profile extraction model name is required")
        if max_output_tokens < 1:
            raise ValueError("profile extraction max output tokens must be positive")
        self._client = client
        self._model_name = model_name
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens

    @property
    def extractor_version(self) -> str:
        return (
            f"{OPENAI_PROFILE_EXTRACTOR_VERSION};"
            f"temperature={self._temperature:g};max_output_tokens={self._max_output_tokens}"
        )

    @property
    def model_name(self) -> str:
        return self._model_name

    @trace_boundary(
        name="llm.extract_resume",
        run_type="llm",
        process_inputs=safe_profile_extraction_inputs,
        process_outputs=safe_profile_extraction_output,
        process_error=safe_profile_extraction_error,
    )
    async def extract_resume(self, text: str) -> ExtractedResumeProfile:
        if not text.strip():
            raise _empty_source_error("resume")
        try:
            response = await self._client.responses.parse(
                model=self._model_name,
                input=[
                    {"role": "system", "content": EXTRACT_RESUME_PROMPT},
                    {"role": "user", "content": text},
                ],
                text_format=ExtractedResumeProfile,
                max_output_tokens=self._max_output_tokens,
                temperature=self._temperature,
                store=False,
            )
            record_openai_response_usage(response)
        except (OpenAIError, ValueError) as error:
            raise _provider_or_parse_error(
                source="resume",
                model_name=self._model_name,
                error=error,
            ) from error
        facts = response.output_parsed
        if facts is None or not facts.has_material_content():
            raise _no_material_facts_error("resume", model_name=self._model_name)
        return facts

    @trace_boundary(
        name="llm.extract_website",
        run_type="llm",
        process_inputs=safe_profile_extraction_inputs,
        process_outputs=safe_profile_extraction_output,
        process_error=safe_profile_extraction_error,
    )
    async def extract_website(self, text: str) -> ExtractedWebsiteProfile:
        if not text.strip():
            raise _empty_source_error("website")
        try:
            response = await self._client.responses.parse(
                model=self._model_name,
                input=[
                    {"role": "system", "content": EXTRACT_WEBSITE_PROMPT},
                    {"role": "user", "content": text},
                ],
                text_format=ExtractedWebsiteProfile,
                max_output_tokens=self._max_output_tokens,
                temperature=self._temperature,
                store=False,
            )
            record_openai_response_usage(response)
        except (OpenAIError, ValueError) as error:
            raise _provider_or_parse_error(
                source="website",
                model_name=self._model_name,
                error=error,
            ) from error
        facts = response.output_parsed
        if facts is None or not facts.has_material_content():
            raise _no_material_facts_error("website", model_name=self._model_name)
        return facts


def _empty_source_error(source: _ProfileSourceKind) -> ProfileExtractionError:
    return ProfileExtractionError(
        f"{source} text is empty",
        error_code="empty_source_text",
        error_origin="source_validation",
        detail=f"{source.capitalize()} text was empty",
        model_name=None,
        retryable=False,
        cause_type=None,
        http_status_code=422,
    )


def _no_material_facts_error(
    source: _ProfileSourceKind,
    *,
    model_name: str,
) -> ProfileExtractionError:
    return ProfileExtractionError(
        f"{source} extraction produced no professional facts",
        error_code="no_material_facts",
        error_origin="llm_response_validation",
        detail=f"LLM response contained no professional facts for the {source}",
        model_name=model_name,
        retryable=False,
        cause_type=None,
        http_status_code=422,
    )


def _provider_or_parse_error(
    *,
    source: _ProfileSourceKind,
    model_name: str,
    error: OpenAIError | ValueError,
) -> ProfileExtractionError:
    cause_type = type(error).__name__
    if isinstance(error, APITimeoutError):
        return ProfileExtractionError(
            f"{source} profile extraction failed",
            error_code="provider_timeout",
            error_origin="llm_provider",
            detail="LLM provider timed out",
            model_name=model_name,
            retryable=True,
            cause_type=cause_type,
            http_status_code=503,
        )
    if isinstance(error, APIConnectionError):
        return ProfileExtractionError(
            f"{source} profile extraction failed",
            error_code="provider_connection_error",
            error_origin="llm_provider",
            detail="Could not connect to the LLM provider",
            model_name=model_name,
            retryable=True,
            cause_type=cause_type,
            http_status_code=503,
        )
    if isinstance(error, RateLimitError):
        return ProfileExtractionError(
            f"{source} profile extraction failed",
            error_code="provider_rate_limited",
            error_origin="llm_provider",
            detail="LLM provider rate limit exceeded",
            model_name=model_name,
            retryable=True,
            cause_type=cause_type,
            http_status_code=503,
            provider_status_code=error.status_code,
        )
    if isinstance(error, APIStatusError):
        retryable = error.status_code in {408, 409, 429} or error.status_code >= 500
        return ProfileExtractionError(
            f"{source} profile extraction failed",
            error_code="provider_api_error",
            error_origin="llm_provider",
            detail=f"LLM provider returned HTTP {error.status_code}",
            model_name=model_name,
            retryable=retryable,
            cause_type=cause_type,
            http_status_code=503 if retryable else 502,
            provider_status_code=error.status_code,
        )
    if isinstance(error, OpenAIError):
        return ProfileExtractionError(
            f"{source} profile extraction failed",
            error_code="provider_api_error",
            error_origin="llm_provider",
            detail="LLM provider request failed",
            model_name=model_name,
            retryable=False,
            cause_type=cause_type,
            http_status_code=502,
        )
    return ProfileExtractionError(
        f"{source} profile extraction failed",
        error_code="structured_output_invalid",
        error_origin="llm_response_parsing",
        detail=f"LLM response did not match the required {source} profile schema",
        model_name=model_name,
        retryable=False,
        cause_type=cause_type,
        http_status_code=502,
    )


__all__ = [
    "EXTRACT_RESUME_PROMPT_VERSION",
    "EXTRACT_WEBSITE_PROMPT_VERSION",
    "OPENAI_PROFILE_EXTRACTOR_VERSION",
    "OpenAIProfileExtractor",
    "ProfileExtractor",
]
