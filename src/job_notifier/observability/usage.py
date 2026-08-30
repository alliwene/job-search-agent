"""Per-run LLM metering and hard cost ceilings without retaining model content."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from langsmith import get_current_run_tree
from langsmith.schemas import ExtractedUsageMetadata
from openai.types.responses.response_usage import ResponseUsage

from job_notifier.config import CostGuardSettings
from job_notifier.exceptions import JobNotifierError

_ONE_MILLION = Decimal(1_000_000)


class LLMUsageBudgetExceededError(JobNotifierError):
    """Raised before another call, or after a response, when a run exceeds a ceiling."""


@dataclass(frozen=True, slots=True)
class LLMUsageSnapshot:
    """Content-free usage record suitable for persistence, logs, and metrics."""

    calls: int
    errors: int
    duration_ms: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_microusd: int
    budget_exceeded: bool


class LLMUsageCollector:
    """Mutable run-local meter hidden behind a ContextVar execution boundary."""

    def __init__(self, limits: CostGuardSettings) -> None:
        self._limits = limits
        self._calls = 0
        self._errors = 0
        self._duration_ms = 0
        self._input_tokens = 0
        self._output_tokens = 0
        self._budget_exceeded = False

    def reserve_call(self) -> None:
        """Reject a new LLM call before it can incur spend."""
        if self._calls >= self._limits.max_llm_calls_per_run:
            self._budget_exceeded = True
            raise LLMUsageBudgetExceededError("per-run LLM call limit exceeded")
        self._calls += 1

    def complete_call(self, *, duration_ms: int, failed: bool) -> None:
        """Record content-free call latency and failure state."""
        self._duration_ms += max(duration_ms, 0)
        if failed:
            self._errors += 1

    def record_tokens(self, usage: ResponseUsage) -> None:
        """Add provider tokens, then stop the run if a post-call cap was crossed."""
        self._input_tokens += usage.input_tokens
        self._output_tokens += usage.output_tokens
        if self._input_tokens > self._limits.max_llm_input_tokens_per_run:
            self._budget_exceeded = True
            raise LLMUsageBudgetExceededError("per-run LLM input-token limit exceeded")
        if self._output_tokens > self._limits.max_llm_output_tokens_per_run:
            self._budget_exceeded = True
            raise LLMUsageBudgetExceededError("per-run LLM output-token limit exceeded")
        if self._estimated_cost() > self._limits.max_estimated_cost_usd_per_run:
            self._budget_exceeded = True
            raise LLMUsageBudgetExceededError("per-run estimated LLM cost limit exceeded")

    def snapshot(self) -> LLMUsageSnapshot:
        """Return an immutable content-free view of the current totals."""
        estimated_microusd = int(
            (self._estimated_cost() * _ONE_MILLION).to_integral_value(rounding=ROUND_HALF_UP)
        )
        return LLMUsageSnapshot(
            calls=self._calls,
            errors=self._errors,
            duration_ms=self._duration_ms,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            total_tokens=self._input_tokens + self._output_tokens,
            estimated_cost_microusd=estimated_microusd,
            budget_exceeded=self._budget_exceeded,
        )

    def _estimated_cost(self) -> Decimal:
        input_cost = (
            Decimal(self._input_tokens)
            * self._limits.input_cost_usd_per_million_tokens
            / _ONE_MILLION
        )
        output_cost = (
            Decimal(self._output_tokens)
            * self._limits.output_cost_usd_per_million_tokens
            / _ONE_MILLION
        )
        return input_cost + output_cost


_active_collector: ContextVar[LLMUsageCollector | None] = ContextVar(
    "job_notifier_llm_usage_collector",
    default=None,
)


@contextmanager
def collect_llm_usage(limits: CostGuardSettings) -> Iterator[LLMUsageCollector]:
    """Install an isolated meter for one graph execution and restore prior context."""
    collector = LLMUsageCollector(limits)
    token = _active_collector.set(collector)
    try:
        yield collector
    finally:
        _active_collector.reset(token)


def record_llm_call_started() -> None:
    """Reserve one call against the active run before invoking a provider."""
    collector = _active_collector.get()
    if collector is not None:
        collector.reserve_call()


def record_llm_call_completed(*, duration_ms: int, failed: bool) -> None:
    """Record latency and error state for an already-reserved call."""
    collector = _active_collector.get()
    if collector is not None:
        collector.complete_call(duration_ms=duration_ms, failed=failed)


def record_openai_response_usage(response: object) -> None:
    """Read usage from a real response while tolerating minimal test doubles."""
    usage = vars(response).get("usage")
    record_openai_usage(usage if isinstance(usage, ResponseUsage) else None)


def record_openai_usage(usage: ResponseUsage | None) -> None:
    """Attach tokens to LangSmith and the active per-run cost meter."""
    if usage is None:
        return
    run = get_current_run_tree()
    if run is not None:
        usage_metadata: ExtractedUsageMetadata = {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "total_tokens": usage.total_tokens,
            "input_token_details": {"cache_read": usage.input_tokens_details.cached_tokens},
            "output_token_details": {"reasoning": usage.output_tokens_details.reasoning_tokens},
        }
        run.set(usage_metadata=usage_metadata)
    collector = _active_collector.get()
    if collector is not None:
        collector.record_tokens(usage)


__all__ = [
    "LLMUsageBudgetExceededError",
    "LLMUsageCollector",
    "LLMUsageSnapshot",
    "collect_llm_usage",
    "record_llm_call_completed",
    "record_llm_call_started",
    "record_openai_response_usage",
    "record_openai_usage",
]
