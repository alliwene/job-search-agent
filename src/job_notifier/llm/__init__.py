"""Language-model client and query-generation adapters."""

from job_notifier.llm.factory import create_openai_client
from job_notifier.llm.query_generator import (
    GeneratedSearchQuery,
    GeneratedSearchQuerySet,
    OpenAISearchQueryGenerator,
    QueryGenerationError,
)

__all__ = [
    "GeneratedSearchQuery",
    "GeneratedSearchQuerySet",
    "OpenAISearchQueryGenerator",
    "QueryGenerationError",
    "create_openai_client",
]
