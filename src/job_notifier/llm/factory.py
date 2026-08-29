"""Construct provider SDK clients from logical application settings."""

from openai import AsyncOpenAI

from job_notifier.config import LLMSettings
from job_notifier.exceptions import ConfigurationError


def create_openai_client(settings: LLMSettings) -> AsyncOpenAI:
    """Build the one OpenAI client shared by model-role adapters."""
    if settings.provider.casefold() != "openai":
        raise ConfigurationError("LLM_PROVIDER must be openai for the configured LLM adapter")
    if settings.api_key is None:
        raise ConfigurationError("OPENAI_API_KEY is required for OpenAI-backed LLM roles")
    return AsyncOpenAI(
        api_key=settings.api_key.get_secret_value(),
        timeout=settings.timeout_seconds,
        max_retries=2,
    )
