"""Tests for bounded structured-output query generation."""

import json
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest
from openai import AsyncOpenAI

from job_notifier.domain.jobs import SearchPreferences
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.llm.query_generator import (
    GeneratedSearchQuery,
    GeneratedSearchQuerySet,
    OpenAISearchQueryGenerator,
    QueryGenerationError,
)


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


def _profile() -> CandidateProfile:
    return CandidateProfile(
        profile_id=UUID(int=1),
        user_id=UUID(int=2),
        version=3,
        current_titles=("Machine Learning Engineer",),
        skills=("Python", "LLMs"),
    )


@pytest.mark.asyncio
async def test_query_generator_uses_bounded_structured_output_without_identifiers() -> None:
    output = GeneratedSearchQuerySet(
        queries=(
            GeneratedSearchQuery(
                terms="Applied AI Engineer Python",
                target_title="Applied AI Engineer",
                location="London",
                rationale="Matches explicit title and location preferences.",
            ),
            GeneratedSearchQuery(
                terms="Machine Learning Engineer LLM",
                target_title="Machine Learning Engineer",
                rationale="Broadens the search within demonstrated experience.",
            ),
        )
    )
    client = _FakeClient(output)
    generator = OpenAISearchQueryGenerator(
        client=cast(AsyncOpenAI, client),
        model_name="query-model",
        uuid_factory=lambda: UUID(int=10),
    )

    queries = await generator.generate(
        profile=_profile(),
        preferences=SearchPreferences(
            desired_titles=("Applied AI Engineer",),
            preferred_locations=("London",),
        ),
        max_queries=1,
    )

    call = client.responses.calls[0]
    assert call["text_format"] is GeneratedSearchQuerySet
    assert call["store"] is False
    assert call["model"] == "query-model"
    payload = json.loads(call["input"][1]["content"])
    assert payload["maximum_queries"] == 1
    assert "profile_id" not in payload["candidate_profile"]
    assert "user_id" not in payload["candidate_profile"]
    assert len(queries) == 1
    assert queries[0].query_id == UUID(int=10)
    assert queries[0].terms == "Applied AI Engineer"
    assert queries[0].target_title == "Applied AI Engineer"


@pytest.mark.asyncio
async def test_query_generator_deduplicates_equivalent_provider_output() -> None:
    first = GeneratedSearchQuery(
        terms="Senior Data Scientist GenAI",
        target_title="Senior Data Scientist",
        remote_only=True,
        rationale="Matches desired role.",
    )
    second = first.model_copy(update={"terms": "Senior Data Scientist Python LLM"})
    generator = OpenAISearchQueryGenerator(
        client=cast(
            AsyncOpenAI,
            _FakeClient(GeneratedSearchQuerySet(queries=(first, second))),
        ),
        model_name="query-model",
    )

    queries = await generator.generate(
        profile=_profile(),
        preferences=SearchPreferences(),
        max_queries=8,
    )

    assert len(queries) == 1
    assert queries[0].terms == "Senior Data Scientist"


@pytest.mark.asyncio
async def test_query_generator_wraps_provider_validation_errors() -> None:
    generator = OpenAISearchQueryGenerator(
        client=cast(AsyncOpenAI, _FakeClient(ValueError("invalid output"))),
        model_name="query-model",
    )

    with pytest.raises(QueryGenerationError, match="failed"):
        await generator.generate(
            profile=_profile(),
            preferences=SearchPreferences(),
            max_queries=8,
        )
