"""Tests for the structured-output LLM extraction adapter."""

from types import SimpleNamespace
from typing import Any, cast

import httpx2
import pytest
from openai import APITimeoutError, AsyncOpenAI, RateLimitError

from job_notifier.config import Environment, LLMSettings, Settings
from job_notifier.domain.profiles import (
    ExtractedResumeProfile,
    ExtractedWebsiteProfile,
)
from job_notifier.exceptions import ConfigurationError
from job_notifier.persistence.database import Database
from job_notifier.personalization.exceptions import ProfileExtractionError
from job_notifier.personalization.factory import create_personalization_service
from job_notifier.personalization.profile_extractor import OpenAIProfileExtractor


class _FakeResponses:
    def __init__(self, output: object) -> None:
        self.output = output
        self.calls: list[dict[str, Any]] = []

    async def parse(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        if isinstance(self.output, Exception):
            raise self.output
        return SimpleNamespace(output_parsed=self.output)


class _FakeClient:
    def __init__(self, output: object) -> None:
        self.responses = _FakeResponses(output)


@pytest.mark.asyncio
async def test_resume_extraction_uses_pydantic_output_without_provider_storage() -> None:
    client = _FakeClient(ExtractedResumeProfile(skills=("Python",)))
    extractor = OpenAIProfileExtractor(
        client=cast(AsyncOpenAI, client),
        model_name="profile-model",
    )

    facts = await extractor.extract_resume("Experienced Python engineer")

    assert facts.skills == ("Python",)
    assert client.responses.calls[0]["text_format"] is ExtractedResumeProfile
    assert client.responses.calls[0]["store"] is False
    assert client.responses.calls[0]["model"] == "profile-model"
    assert client.responses.calls[0]["max_output_tokens"] == 4_096


@pytest.mark.asyncio
async def test_website_extraction_uses_website_schema() -> None:
    client = _FakeClient(ExtractedWebsiteProfile(headline="Applied AI Engineer"))
    extractor = OpenAIProfileExtractor(
        client=cast(AsyncOpenAI, client),
        model_name="profile-model",
    )

    facts = await extractor.extract_website("Applied AI Engineer")

    assert facts.headline == "Applied AI Engineer"
    assert client.responses.calls[0]["text_format"] is ExtractedWebsiteProfile


@pytest.mark.asyncio
async def test_extraction_rejects_empty_or_unusable_output() -> None:
    extractor = OpenAIProfileExtractor(
        client=cast(AsyncOpenAI, _FakeClient(ExtractedResumeProfile())),
        model_name="profile-model",
    )

    with pytest.raises(ProfileExtractionError, match="no professional facts") as no_facts:
        await extractor.extract_resume("No extractable facts")

    assert no_facts.value.error_code == "no_material_facts"
    assert no_facts.value.error_origin == "llm_response_validation"
    assert no_facts.value.http_status_code == 422

    with pytest.raises(ProfileExtractionError, match="text is empty") as empty_source:
        await extractor.extract_resume("  ")

    assert empty_source.value.error_code == "empty_source_text"
    assert empty_source.value.error_origin == "source_validation"
    assert empty_source.value.model_name is None
    assert empty_source.value.http_status_code == 422


@pytest.mark.asyncio
async def test_provider_validation_errors_are_wrapped() -> None:
    extractor = OpenAIProfileExtractor(
        client=cast(AsyncOpenAI, _FakeClient(ValueError("invalid structured output"))),
        model_name="profile-model",
    )

    with pytest.raises(ProfileExtractionError, match="failed") as captured:
        await extractor.extract_resume("Profile text")

    assert captured.value.error_code == "structured_output_invalid"
    assert captured.value.error_origin == "llm_response_parsing"
    assert captured.value.detail == "LLM response did not match the required resume profile schema"
    assert captured.value.model_name == "profile-model"
    assert captured.value.retryable is False
    assert captured.value.cause_type == "ValueError"
    assert captured.value.http_status_code == 502


@pytest.mark.parametrize(
    ("provider_error", "error_code", "provider_status_code"),
    [
        (
            APITimeoutError(httpx2.Request("POST", "https://llm.example.test/v1/responses")),
            "provider_timeout",
            None,
        ),
        (
            RateLimitError(
                "sensitive provider message",
                response=httpx2.Response(
                    429,
                    request=httpx2.Request("POST", "https://llm.example.test/v1/responses"),
                ),
                body={"raw": "must not be exposed"},
            ),
            "provider_rate_limited",
            429,
        ),
    ],
)
@pytest.mark.asyncio
async def test_retryable_provider_failures_are_classified_without_raw_details(
    provider_error: Exception,
    error_code: str,
    provider_status_code: int | None,
) -> None:
    extractor = OpenAIProfileExtractor(
        client=cast(AsyncOpenAI, _FakeClient(provider_error)),
        model_name="profile-model",
    )

    with pytest.raises(ProfileExtractionError) as captured:
        await extractor.extract_website("Profile text")

    assert captured.value.error_code == error_code
    assert captured.value.error_origin == "llm_provider"
    assert captured.value.retryable is True
    assert captured.value.http_status_code == 503
    assert captured.value.provider_status_code == provider_status_code
    assert "sensitive" not in captured.value.detail
    assert "must not be exposed" not in captured.value.detail


@pytest.mark.asyncio
async def test_personalization_factory_reports_missing_model_as_configuration_error() -> None:
    settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        llm=LLMSettings(
            _env_file=None,
            api_key="secret",
            query_model="auto",
            scoring_model="auto",
            summarization_model="auto",
            profile_extraction_model="",
        ),
    )
    database = Database(settings.database)
    try:
        with pytest.raises(ConfigurationError, match="PROFILE_EXTRACTION_MODEL"):
            async with create_personalization_service(
                settings=settings,
                database=database,
            ):
                pass
    finally:
        await database.dispose()
