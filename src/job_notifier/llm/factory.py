"""Construct provider SDK clients and logical LLM-role adapters from settings."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from openai import AsyncOpenAI

from job_notifier.config import LLMSettings
from job_notifier.exceptions import ConfigurationError
from job_notifier.llm.query_generator import OpenAISearchQueryGenerator


def create_openai_client(settings: LLMSettings) -> AsyncOpenAI:
    """Build the one OpenAI client shared by model-role adapters."""
    if settings.provider.casefold() != "openai":
        raise ConfigurationError("LLM_PROVIDER must be openai for the configured LLM adapter")
    if settings.api_key is None:
        raise ConfigurationError("OPENAI_API_KEY is required for OpenAI-backed LLM roles")
    return AsyncOpenAI(
        api_key=settings.api_key.get_secret_value(),
        base_url=settings.base_url,
        timeout=settings.timeout_seconds,
        max_retries=2,
    )


@asynccontextmanager
async def create_search_query_generator(
    settings: LLMSettings,
) -> AsyncIterator[OpenAISearchQueryGenerator]:
    """Own the OpenAI client used by the query-generation model role."""
    client = create_openai_client(settings)
    try:
        yield OpenAISearchQueryGenerator(
            client=client,
            model_name=settings.query_model,
            temperature=settings.temperature,
            max_output_tokens=settings.query_generation_max_output_tokens,
        )
    finally:
        await client.close()
