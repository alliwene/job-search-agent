"""Tests for the structured-output LLM extraction adapter."""

from types import SimpleNamespace
from typing import Any, cast

import pytest
from openai import AsyncOpenAI

from job_notifier.config import Environment, LLMSettings, Settings
from job_notifier.domain.models import ExtractedResumeProfile, ExtractedWebsiteProfile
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

    with pytest.raises(ProfileExtractionError, match="no professional facts"):
        await extractor.extract_resume("No extractable facts")

    with pytest.raises(ProfileExtractionError, match="text is empty"):
        await extractor.extract_resume("  ")


@pytest.mark.asyncio
async def test_provider_validation_errors_are_wrapped() -> None:
    extractor = OpenAIProfileExtractor(
        client=cast(AsyncOpenAI, _FakeClient(ValueError("invalid structured output"))),
        model_name="profile-model",
    )

    with pytest.raises(ProfileExtractionError, match="failed"):
        await extractor.extract_resume("Profile text")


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
