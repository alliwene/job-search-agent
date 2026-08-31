"""Provider-neutral structured query generation for the reusable workflow."""

import json
from collections.abc import Callable
from typing import Protocol
from uuid import UUID, uuid4

from openai import AsyncOpenAI, OpenAIError
from pydantic import Field

from job_notifier.domain.models import (
    CandidateProfile,
    DomainModel,
    SearchPreferences,
    SearchQuery,
)
from job_notifier.exceptions import JobNotifierError
from job_notifier.llm.query_prompts import GENERATE_QUERIES_PROMPT, GENERATE_QUERIES_PROMPT_VERSION
from job_notifier.observability.decorators import trace_boundary
from job_notifier.observability.privacy import (
    safe_query_generation_inputs,
    safe_query_generation_output,
)
from job_notifier.observability.usage import record_openai_response_usage

OPENAI_QUERY_GENERATOR_VERSION = "openai_responses_structured_v2"


class QueryGenerationError(JobNotifierError):
    """Raised when structured query generation cannot produce a usable plan."""


class SearchQueryGenerator(Protocol):
    """Create bounded provider-neutral search queries from one profile snapshot."""

    async def generate(
        self,
        *,
        profile: CandidateProfile,
        preferences: SearchPreferences,
        max_queries: int,
    ) -> tuple[SearchQuery, ...]:
        """Return one or more validated search queries."""
        ...


class GeneratedSearchQuery(DomainModel):
    """One LLM-produced query before application-owned identity is assigned."""

    terms: str = Field(min_length=1, max_length=500)
    target_title: str = Field(min_length=1, max_length=200)
    location: str | None = None
    remote_only: bool = False
    rationale: str = Field(min_length=1, max_length=1_000)


class GeneratedSearchQuerySet(DomainModel):
    """Bounded structured-output wrapper for query generation."""

    queries: tuple[GeneratedSearchQuery, ...] = Field(min_length=1, max_length=50)


class OpenAISearchQueryGenerator:
    """Generate validated search queries with the OpenAI Responses API."""

    def __init__(
        self,
        *,
        client: AsyncOpenAI,
        model_name: str,
        temperature: float = 0.0,
        max_output_tokens: int = 2_048,
        uuid_factory: Callable[[], UUID] = uuid4,
    ) -> None:
        if not model_name.strip():
            raise ValueError("a query-generation model name is required")
        if max_output_tokens < 1:
            raise ValueError("query-generation max output tokens must be positive")
        self._client = client
        self._model_name = model_name
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens
        self._uuid_factory = uuid_factory

    @property
    def generator_version(self) -> str:
        """Return a stable implementation and parameter fingerprint."""
        return (
            f"{OPENAI_QUERY_GENERATOR_VERSION};"
            f"temperature={self._temperature:g};max_output_tokens={self._max_output_tokens}"
        )

    @property
    def model_name(self) -> str:
        """Return the configured provider model identifier."""
        return self._model_name

    @trace_boundary(
        name="llm.generate_queries",
        run_type="llm",
        process_inputs=safe_query_generation_inputs,
        process_outputs=safe_query_generation_output,
    )
    async def generate(
        self,
        *,
        profile: CandidateProfile,
        preferences: SearchPreferences,
        max_queries: int,
    ) -> tuple[SearchQuery, ...]:
        """Return unique query terms capped by both system and caller policy."""
        if not 1 <= max_queries <= 50:
            raise ValueError("max_queries must be between 1 and 50")
        payload = json.dumps(
            {
                "candidate_profile": profile.model_dump(
                    mode="json",
                    exclude={"profile_id", "user_id", "source_ids"},
                ),
                "search_preferences": preferences.model_dump(mode="json"),
                "maximum_queries": max_queries,
            },
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        try:
            response = await self._client.responses.parse(
                model=self._model_name,
                input=[
                    {"role": "system", "content": GENERATE_QUERIES_PROMPT},
                    {"role": "user", "content": payload},
                ],
                text_format=GeneratedSearchQuerySet,
                max_output_tokens=self._max_output_tokens,
                temperature=self._temperature,
                store=False,
            )
            record_openai_response_usage(response)
        except (OpenAIError, ValueError) as error:
            raise QueryGenerationError("structured query generation failed") from error

        generated = response.output_parsed
        if generated is None:
            raise QueryGenerationError("structured query generation produced no queries")

        unique: dict[tuple[str, str | None, bool], GeneratedSearchQuery] = {}
        for query in generated.queries:
            key = (
                query.target_title.casefold(),
                query.location.casefold() if query.location else None,
                query.remote_only,
            )
            unique.setdefault(key, query)
        return tuple(
            SearchQuery(
                query_id=self._uuid_factory(),
                terms=query.target_title,
                **query.model_dump(exclude={"terms"}),
            )
            for query in tuple(unique.values())[:max_queries]
        )


__all__ = [
    "GENERATE_QUERIES_PROMPT_VERSION",
    "OPENAI_QUERY_GENERATOR_VERSION",
    "GeneratedSearchQuery",
    "GeneratedSearchQuerySet",
    "OpenAISearchQueryGenerator",
    "QueryGenerationError",
    "SearchQueryGenerator",
]
