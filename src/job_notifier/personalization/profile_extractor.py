"""Structured professional-fact extraction behind a provider-neutral protocol."""

from typing import Protocol

from openai import AsyncOpenAI, OpenAIError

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
            raise ProfileExtractionError("resume text is empty")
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
            raise ProfileExtractionError("resume profile extraction failed") from error
        facts = response.output_parsed
        if facts is None or not facts.has_material_content():
            raise ProfileExtractionError("resume extraction produced no professional facts")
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
            raise ProfileExtractionError("website text is empty")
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
            raise ProfileExtractionError("website profile extraction failed") from error
        facts = response.output_parsed
        if facts is None or not facts.has_material_content():
            raise ProfileExtractionError("website extraction produced no professional facts")
        return facts


__all__ = [
    "EXTRACT_RESUME_PROMPT_VERSION",
    "EXTRACT_WEBSITE_PROMPT_VERSION",
    "OPENAI_PROFILE_EXTRACTOR_VERSION",
    "OpenAIProfileExtractor",
    "ProfileExtractor",
]
