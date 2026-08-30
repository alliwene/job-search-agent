"""LangSmith root execution, privacy controls, and PostgreSQL correlation."""

from dataclasses import dataclass
from typing import Any, Protocol, cast

from langchain_core.runnables import RunnableConfig
from langsmith import Client, trace, tracing_context

from job_notifier.config import Settings
from job_notifier.graph.context import RunContext
from job_notifier.graph.graph import graph
from job_notifier.graph.state import JobSearchState
from job_notifier.logging import bind_log_context
from job_notifier.observability.privacy import (
    provider_search_content_tracing,
    retain_safe_trace_payload,
    safe_graph_output,
    safe_trace_payload,
)


class CompiledGraph(Protocol):
    """Minimal compiled-graph surface consumed by the observable runner."""

    async def ainvoke(
        self,
        input: dict[str, object],
        config: RunnableConfig | None = None,
        *,
        context: RunContext,
    ) -> dict[str, Any]:
        """Execute one graph invocation."""
        ...


@dataclass(frozen=True, slots=True)
class TraceConfiguration:
    """Non-secret tracing policy attached to the process-level graph runner."""

    enabled: bool
    project: str
    environment: str
    include_search_content: bool = False


def build_root_metadata(context: RunContext) -> dict[str, object]:
    """Build privacy-safe root metadata shared by graph children."""
    profile = context.artifacts.profile
    return {
        "user_id": str(context.user_id),
        "search_run_id": str(context.search_run_id),
        "profile_id": str(profile.profile_id) if profile is not None else None,
        "profile_version": profile.version if profile is not None else None,
        "schedule_id": str(context.schedule_id) if context.schedule_id else None,
        "environment": context.environment,
        "graph_version": context.graph_version,
        "configuration_version": context.configuration_version,
        "trigger_type": context.trigger_type.value,
    }


def build_root_tags(context: RunContext) -> list[str]:
    """Build low-cardinality tags without names, addresses, or contact details."""
    return [
        f"environment:{context.environment}",
        "workflow:job-search",
        f"trigger:{context.trigger_type.value}",
    ]


class JobSearchGraphRunner:
    """Execute the reusable graph inside one correlated LangSmith root trace."""

    def __init__(
        self,
        *,
        trace_configuration: TraceConfiguration,
        client: Client | None = None,
        compiled_graph: CompiledGraph | None = None,
    ) -> None:
        if trace_configuration.enabled and client is None:
            raise ValueError("an enabled graph runner requires a LangSmith client")
        self._trace_configuration = trace_configuration
        self._client = client
        self._graph = compiled_graph or cast(CompiledGraph, graph)

    async def run(self, context: RunContext) -> JobSearchState:
        """Run with identifiers only, preserving one root ID across LangSmith and PostgreSQL."""
        if context.environment != self._trace_configuration.environment:
            raise ValueError("run context environment does not match the trace configuration")
        with (
            bind_log_context(
                user_id=context.user_id,
                search_run_id=context.search_run_id,
                schedule_id=context.schedule_id,
            ),
            provider_search_content_tracing(
                enabled=self._trace_configuration.include_search_content
            ),
        ):
            return await self._run_correlated(context)

    async def _run_correlated(self, context: RunContext) -> JobSearchState:
        """Execute after structured-log correlation has been installed."""
        metadata = build_root_metadata(context)
        tags = build_root_tags(context)
        workflow_config: RunnableConfig = {
            "run_name": "job_search_workflow",
            "tags": tags,
            "metadata": metadata,
        }
        if not self._trace_configuration.enabled:
            result = await self._graph.ainvoke({}, workflow_config, context=context)
            return cast(JobSearchState, result)

        trace_id = context.langsmith_trace_id
        if trace_id is None or trace_id != context.search_run_id:
            raise ValueError(
                "enabled tracing requires search_run_id as the LangSmith root trace ID"
            )
        client = self._client
        if client is None:
            raise RuntimeError("LangSmith client is unavailable")

        with tracing_context(
            enabled=True,
            client=client,
            project_name=self._trace_configuration.project,
            tags=tags,
            metadata=metadata,
        ):
            async with trace(
                "job_search_run",
                run_type="chain",
                inputs=safe_trace_payload(
                    "job_search.input.v1",
                    search_run_id=str(context.search_run_id),
                ),
                project_name=self._trace_configuration.project,
                tags=tags,
                metadata=metadata,
                client=client,
                run_id=trace_id,
                exceptions_to_handle=(Exception,),
            ) as root_run:
                try:
                    result = await self._graph.ainvoke({}, workflow_config, context=context)
                except Exception:
                    root_run.end(error="job search graph execution failed")
                    raise
                refreshed_metadata = build_root_metadata(context)
                root_run.add_metadata(refreshed_metadata)
                root_run.add_outputs(safe_graph_output(result))
        return cast(JobSearchState, result)

    def close(self, *, timeout_seconds: float = 5.0) -> None:
        """Flush background trace writes before a short-lived worker exits."""
        if self._client is not None:
            self._client.flush(timeout=timeout_seconds)
            self._client.close(timeout=timeout_seconds)


def create_job_search_graph_runner(settings: Settings) -> JobSearchGraphRunner:
    """Create a privacy-hardened process-level runner from validated settings."""
    tracing = settings.langsmith
    client = None
    if tracing.tracing:
        if tracing.api_key is None:
            raise ValueError("LANGSMITH_API_KEY is required when tracing is enabled")
        workspace_id = tracing.workspace_id.strip() if tracing.workspace_id else None
        client = Client(
            api_url=tracing.endpoint,
            api_key=tracing.api_key.get_secret_value(),
            workspace_id=workspace_id or None,
            hide_inputs=True if tracing.hide_inputs else retain_safe_trace_payload,
            hide_outputs=True if tracing.hide_outputs else retain_safe_trace_payload,
            timeout_ms=round(tracing.timeout_seconds * 1_000),
        )
    return JobSearchGraphRunner(
        trace_configuration=TraceConfiguration(
            enabled=tracing.tracing,
            project=tracing.project,
            environment=settings.environment.value,
            include_search_content=tracing.include_search_content,
        ),
        client=client,
    )
