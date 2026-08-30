"""LLM token accounting without retaining prompts or model responses."""

from langsmith import get_current_run_tree
from langsmith.schemas import ExtractedUsageMetadata
from openai.types.responses.response_usage import ResponseUsage


def record_openai_response_usage(response: object) -> None:
    """Read usage from a real response while tolerating minimal test doubles."""
    usage = vars(response).get("usage")
    record_openai_usage(usage if isinstance(usage, ResponseUsage) else None)


def record_openai_usage(usage: ResponseUsage | None) -> None:
    """Attach token counts to the active LangSmith LLM span, if one exists."""
    run = get_current_run_tree()
    if run is None or usage is None:
        return
    usage_metadata: ExtractedUsageMetadata = {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "total_tokens": usage.total_tokens,
        "input_token_details": {"cache_read": usage.input_tokens_details.cached_tokens},
        "output_token_details": {"reasoning": usage.output_tokens_details.reasoning_tokens},
    }
    run.set(usage_metadata=usage_metadata)


__all__ = ["record_openai_response_usage", "record_openai_usage"]
