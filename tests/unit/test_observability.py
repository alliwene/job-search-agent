"""Privacy, correlation, instrumentation, and token-accounting tests."""

import json
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

import httpx
import pytest
from langchain_core.runnables import RunnableConfig
from langsmith import Client, tracing_context
from langsmith.run_helpers import is_traceable_function
from openai import AsyncOpenAI
from openai.types.responses.response_usage import (
    InputTokensDetails,
    OutputTokensDetails,
    ResponseUsage,
)

from job_notifier.config import CostGuardSettings, LangSmithSettings, Settings
from job_notifier.domain.enums import TriggerType
from job_notifier.domain.jobs import (
    JobSearchRequest,
    RawJob,
    SearchPreferences,
    SearchQuery,
)
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.graph.context import RunContext, ServiceContainer
from job_notifier.llm.query_generator import OpenAISearchQueryGenerator
from job_notifier.observability.boundaries import send_notification
from job_notifier.observability.decorators import trace_boundary
from job_notifier.observability.privacy import (
    provider_search_content_tracing,
    safe_graph_output,
    safe_profile_extraction_inputs,
    safe_provider_search_error,
    safe_provider_search_inputs,
    safe_provider_search_output,
    safe_query_generation_inputs,
    safe_query_generation_output,
    safe_website_fetch_inputs,
    safe_website_ingestion_error,
)
from job_notifier.observability.stage_tracing import trace_workflow_stage
from job_notifier.observability.tracing import (
    JobSearchGraphRunner,
    TraceConfiguration,
    build_root_metadata,
    build_root_tags,
    create_job_search_graph_runner,
)
from job_notifier.observability.usage import (
    LLMUsageBudgetExceededError,
    collect_llm_usage,
    record_llm_call_completed,
    record_llm_call_started,
    record_openai_usage,
)
from job_notifier.personalization.exceptions import ProfileExtractionError, WebsiteFetchError
from job_notifier.personalization.profile_extractor import OpenAIProfileExtractor
from job_notifier.personalization.service import PersonalizationService
from job_notifier.personalization.website_parser import WebsiteParser
from job_notifier.scoring.scorer import OpenAIJobScorer
from job_notifier.scoring.service import JobScoringService
from job_notifier.search.exceptions import ProviderResponseError, ProviderTimeoutError
from job_notifier.search.providers.adzuna import AdzunaProvider
from job_notifier.search.providers.jooble import JoobleProvider

_NOW = datetime(2026, 8, 30, 12, 0, tzinfo=UTC)
_USER_ID = UUID(int=1)
_RUN_ID = UUID(int=2)
_PROFILE_ID = UUID(int=3)
_QUERY_ID = UUID(int=4)
_SCHEDULE_ID = UUID(int=5)


def _safe_test_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    return {"secret_provided": bool(inputs.get("secret"))}


def _safe_test_output(output: object) -> dict[str, object]:
    return {"completed": output is not None}


@trace_boundary(
    name="test.boundary",
    run_type="tool",
    process_inputs=_safe_test_inputs,
    process_outputs=_safe_test_output,
)
async def _failing_boundary(secret: str) -> None:
    raise RuntimeError(secret)


class _CompiledGraph:
    def __init__(self) -> None:
        self.config: RunnableConfig | None = None
        self.context: RunContext | None = None

    async def ainvoke(
        self,
        input: dict[str, object],
        config: RunnableConfig | None = None,
        *,
        context: RunContext,
    ) -> dict[str, Any]:
        assert input == {}
        self.config = config
        self.context = context
        return {"status": "success", "selected_job_ids": []}


class _ProviderContentGraph(_CompiledGraph):
    def __init__(self, request: JobSearchRequest) -> None:
        super().__init__()
        self.request = request
        self.projected_input: dict[str, object] | None = None

    async def ainvoke(
        self,
        input: dict[str, object],
        config: RunnableConfig | None = None,
        *,
        context: RunContext,
    ) -> dict[str, Any]:
        self.projected_input = safe_provider_search_inputs({"request": self.request})
        return await super().ainvoke(input, config, context=context)


class _RunTreeRecorder:
    def __init__(self) -> None:
        self.usage_metadata: object = None

    def set(self, *, usage_metadata: object) -> None:
        self.usage_metadata = usage_metadata


class _LangSmithClientRecorder:
    def __init__(self) -> None:
        self.otel_exporter: object | None = None
        self.created: list[dict[str, Any]] = []
        self.updated: list[dict[str, Any]] = []

    def create_run(self, **values: Any) -> None:
        self.created.append(values)

    def update_run(self, **values: Any) -> None:
        self.updated.append(values)


class _InvalidStructuredResponses:
    async def parse(self, **values: Any) -> None:
        del values
        raise ValueError("raw invalid model output must not be traced")


class _InvalidStructuredClient:
    def __init__(self) -> None:
        self.responses = _InvalidStructuredResponses()


@pytest.mark.asyncio
async def test_workflow_stage_trace_exports_only_explicit_safe_summaries() -> None:
    client = _LangSmithClientRecorder()

    with tracing_context(
        enabled=True,
        client=cast(Client, client),
        project_name="job-notifier-test",
    ):
        async with trace_workflow_stage(
            "pipeline.normalize",
            input_schema="pipeline.normalize.input.v1",
            output_schema="pipeline.normalize.output.v1",
            inputs={"raw_job_count": 3, "private_profile": "must not be traced"},
        ) as stage:
            stage.add_outputs(
                status="success",
                normalized_job_count=2,
                private_description="must not be traced",
            )

    assert client.created[0]["inputs"] == {
        "trace_schema": "pipeline.normalize.input.v1",
        "raw_job_count": 3,
    }
    assert client.created[0]["name"] == "pipeline.normalize"
    assert client.created[0]["run_type"] == "tool"
    assert client.updated[0]["outputs"] == {
        "trace_schema": "pipeline.normalize.output.v1",
        "status": "success",
        "normalized_job_count": 2,
    }


def _context(*, trace_id: UUID | None = None) -> RunContext:
    return RunContext(
        user_id=_USER_ID,
        search_run_id=_RUN_ID,
        schedule_id=_SCHEDULE_ID,
        trigger_type=TriggerType.SCHEDULED,
        services=cast(ServiceContainer, object()),
        started_at=_NOW,
        environment="test",
        langsmith_trace_id=trace_id,
    )


def test_root_metadata_and_tags_are_correlated_and_privacy_safe() -> None:
    context = _context(trace_id=_RUN_ID)
    context.artifacts.profile = CandidateProfile(
        profile_id=_PROFILE_ID,
        user_id=_USER_ID,
        version=7,
        headline="Secret Name and private@example.test",
        skills=("Python", "LangGraph"),
    )

    metadata = build_root_metadata(context)
    tags = build_root_tags(context)

    assert metadata["user_id"] == str(_USER_ID)
    assert metadata["search_run_id"] == str(_RUN_ID)
    assert metadata["profile_version"] == 7
    assert metadata["schedule_id"] == str(_SCHEDULE_ID)
    assert metadata["environment"] == "test"
    assert metadata["trigger_type"] == "scheduled"
    assert tags == ["environment:test", "workflow:job-search", "trigger:scheduled"]
    serialized = json.dumps({"metadata": metadata, "tags": tags})
    assert "Secret Name" not in serialized
    assert "private@example.test" not in serialized


@pytest.mark.asyncio
async def test_disabled_runner_passes_correlation_metadata_without_exporting() -> None:
    compiled_graph = _CompiledGraph()
    runner = JobSearchGraphRunner(
        trace_configuration=TraceConfiguration(
            enabled=False,
            project="job-notifier-test",
            environment="test",
        ),
        compiled_graph=compiled_graph,
    )

    result = await runner.run(_context())

    assert result["status"] == "success"
    assert compiled_graph.context is not None
    assert compiled_graph.config is not None
    assert compiled_graph.config["run_name"] == "job_search_workflow"
    assert compiled_graph.config["metadata"]["search_run_id"] == str(_RUN_ID)
    assert compiled_graph.config["tags"] == [
        "environment:test",
        "workflow:job-search",
        "trigger:scheduled",
    ]


@pytest.mark.asyncio
async def test_runner_applies_search_content_trace_policy_to_graph_children() -> None:
    request = JobSearchRequest(
        user_id=_USER_ID,
        search_run_id=_RUN_ID,
        query=SearchQuery(
            query_id=_QUERY_ID,
            terms="Python Engineer",
            target_title="Python Engineer",
            rationale="Explicit target role",
        ),
        country="NG",
    )
    compiled_graph = _ProviderContentGraph(request)
    runner = JobSearchGraphRunner(
        trace_configuration=TraceConfiguration(
            enabled=False,
            project="job-notifier-test",
            environment="test",
            include_search_content=True,
        ),
        compiled_graph=compiled_graph,
    )

    await runner.run(_context())

    assert compiled_graph.projected_input is not None
    assert compiled_graph.projected_input["trace_schema"] == "provider.search.input.v2"
    assert compiled_graph.projected_input["query"] == "Python Engineer"


@pytest.mark.asyncio
async def test_enabled_runner_uses_search_run_id_for_langsmith_root() -> None:
    compiled_graph = _CompiledGraph()
    client = _LangSmithClientRecorder()
    runner = JobSearchGraphRunner(
        trace_configuration=TraceConfiguration(
            enabled=True,
            project="job-notifier-test",
            environment="test",
        ),
        client=cast(Client, client),
        compiled_graph=compiled_graph,
    )

    result = await runner.run(_context(trace_id=_RUN_ID))

    assert result["status"] == "success"
    assert client.created[0]["name"] == "job_search_run"
    assert client.created[0]["id"] == _RUN_ID
    assert client.created[0]["trace_id"] == _RUN_ID
    assert client.updated[0]["outputs"] == {
        "trace_schema": "job_search.output.v1",
        "status": "success",
        "query_count": 0,
        "normalized_job_count": 0,
        "selected_job_count": 0,
        "notification_count": 0,
        "error_code": None,
    }


def test_runner_factory_applies_client_level_privacy_controls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    client = _LangSmithClientRecorder()

    def client_factory(**values: Any) -> Client:
        captured.update(values)
        return cast(Client, client)

    monkeypatch.setattr("job_notifier.observability.tracing.Client", client_factory)
    settings = Settings(
        environment="test",
        langsmith=LangSmithSettings(
            _env_file=None,
            tracing=True,
            api_key="langsmith-secret",
            project="job-notifier-test",
            hide_inputs=True,
            hide_outputs=True,
        ),
    )

    create_job_search_graph_runner(settings)

    assert captured["hide_inputs"] is True
    assert captured["hide_outputs"] is True
    assert captured["api_key"] == "langsmith-secret"
    assert captured["api_url"] == "https://api.smith.langchain.com"


def test_tracing_keeps_privacy_projected_boundary_payloads_visible_by_default() -> None:
    settings = LangSmithSettings(_env_file=None)

    assert settings.hide_inputs is False
    assert settings.hide_outputs is False


def test_runner_client_drops_unmarked_payloads_when_safe_traces_are_visible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def client_factory(**values: Any) -> Client:
        captured.update(values)
        return cast(Client, _LangSmithClientRecorder())

    monkeypatch.setattr("job_notifier.observability.tracing.Client", client_factory)
    settings = Settings(
        environment="test",
        langsmith=LangSmithSettings(
            _env_file=None,
            tracing=True,
            api_key="langsmith-secret",
            hide_inputs=False,
            hide_outputs=False,
        ),
    )

    create_job_search_graph_runner(settings)

    input_filter = captured["hide_inputs"]
    output_filter = captured["hide_outputs"]
    assert callable(input_filter)
    assert callable(output_filter)
    safe_payload = safe_website_fetch_inputs(
        {"url": "https://portfolio.example.test/about?token=secret"}
    )
    assert input_filter({"generated_queries": ["private query"]}) == {
        "trace_schema": "job_search.state.v1",
        "query_count": 1,
    }
    assert output_filter({"error_message": "private failure"}) == {}
    assert output_filter({"output": "normalize"}) == {
        "trace_schema": "job_search.route.output.v1",
        "next_node": "normalize",
    }
    assert input_filter(safe_payload) == safe_payload


def test_privacy_processors_drop_profile_query_and_error_content() -> None:
    secret = "private@example.test senior Python engineer"
    profile = CandidateProfile(
        profile_id=_PROFILE_ID,
        user_id=_USER_ID,
        version=2,
        summary=secret,
        skills=("Python",),
    )
    query = SearchQuery(
        query_id=_QUERY_ID,
        terms=secret,
        target_title="Private target",
        rationale="Private rationale",
    )
    preferences = SearchPreferences(preferred_locations=("Private address",))
    request = JobSearchRequest(
        user_id=_USER_ID,
        search_run_id=_RUN_ID,
        query=query,
        max_results=20,
        country="GB",
    )

    projected = {
        "profile_text": safe_profile_extraction_inputs({"text": secret}),
        "query_input": safe_query_generation_inputs(
            {"profile": profile, "preferences": preferences, "max_queries": 8}
        ),
        "query_output": safe_query_generation_output((query,)),
        "provider_input": safe_provider_search_inputs({"request": request}),
        "graph_output": safe_graph_output(
            {"status": "failed", "error_message": secret, "error_code": "safe_code"}
        ),
        "website_input": safe_website_fetch_inputs(
            {"url": "https://portfolio.example.test/about?token=secret#bio"}
        ),
    }

    serialized = json.dumps(projected)
    assert secret not in serialized
    assert "Private target" not in serialized
    assert "Private rationale" not in serialized
    assert "Private address" not in serialized
    assert projected["query_output"]["query_ids"] == [str(_QUERY_ID)]
    assert projected["graph_output"]["error_code"] == "safe_code"
    assert projected["website_input"]["website_url"] == ("https://portfolio.example.test/about")


def test_provider_traces_can_opt_in_to_search_text_and_safe_job_summaries() -> None:
    request = JobSearchRequest(
        user_id=_USER_ID,
        search_run_id=_RUN_ID,
        query=SearchQuery(
            query_id=_QUERY_ID,
            terms="Senior Python Engineer remote",
            target_title="Senior Python Engineer",
            location="Lagos, Nigeria",
            remote_only=True,
            rationale="private profile-derived rationale",
        ),
        max_results=20,
        country="NG",
    )
    job = RawJob(
        provider="serpapi",
        external_id="job-1",
        title="Python Engineer",
        company_name="Example Ltd",
        country="NG",
        location="Remote",
        description="private full job description",
        url="https://jobs.example.test/job-1?tracking=secret#apply",
        payload={"raw_secret": "must not be traced"},
    )

    with provider_search_content_tracing(enabled=True):
        projected_input = safe_provider_search_inputs({"request": request})
        projected_output = safe_provider_search_output((job,))

    assert projected_input["trace_schema"] == "provider.search.input.v2"
    assert projected_input["query"] == "Senior Python Engineer remote"
    assert projected_input["target_title"] == "Senior Python Engineer"
    assert projected_input["location"] == "Lagos, Nigeria"
    assert projected_output["trace_schema"] == "provider.search.output.v2"
    assert projected_output["jobs"] == [
        {
            "provider": "serpapi",
            "external_id": "job-1",
            "title": "Python Engineer",
            "company_name": "Example Ltd",
            "country": "NG",
            "location": "Remote",
            "remote_type": None,
            "employment_type": None,
            "posted_at": None,
            "url": "https://jobs.example.test/job-1",
        }
    ]
    serialized = json.dumps({"input": projected_input, "output": projected_output})
    assert "private profile-derived rationale" not in serialized
    assert "private full job description" not in serialized
    assert "raw_secret" not in serialized
    assert "tracking=secret" not in serialized


@pytest.mark.parametrize(
    ("error", "error_code", "retryable"),
    [
        (ProviderTimeoutError("SerpApi request timed out"), "provider_timeout", True),
        (
            ProviderResponseError("SerpApi returned an invalid job-search response"),
            "provider_response_error",
            False,
        ),
    ],
)
def test_provider_trace_error_shape_is_actionable_and_safe(
    error: Exception,
    error_code: str,
    retryable: bool,
) -> None:
    message, output = safe_provider_search_error(error)

    assert message.startswith("provider search failed:")
    assert output == {
        "trace_schema": "provider.search.error.v1",
        "status": "failed",
        "error_type": type(error).__name__,
        "error_code": error_code,
        "detail": str(error),
        "retryable": retryable,
    }


def test_all_external_boundaries_are_langsmith_traceable() -> None:
    boundaries = (
        OpenAISearchQueryGenerator.generate,
        OpenAIProfileExtractor.extract_resume,
        OpenAIProfileExtractor.extract_website,
        OpenAIJobScorer.score,
        JobScoringService._score_one,
        AdzunaProvider.search,
        JoobleProvider.search,
        WebsiteParser.parse,
        PersonalizationService._ingest_website,
        send_notification,
    )

    assert all(is_traceable_function(boundary) for boundary in boundaries)


@pytest.mark.asyncio
async def test_failed_website_trace_identifies_safe_url_and_reason() -> None:
    async def public_resolver(host: str, port: int) -> tuple[str, ...]:
        del host, port
        return ("93.184.216.34",)

    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(404, request=request))
    )
    parser = WebsiteParser(
        client=http_client,
        max_bytes=10_000,
        max_characters=10_000,
        max_redirects=1,
        retry_attempts=1,
        address_resolver=public_resolver,
    )
    client = _LangSmithClientRecorder()
    try:
        with (
            tracing_context(
                enabled=True,
                client=cast(Client, client),
                project_name="job-notifier-test",
            ),
            pytest.raises(WebsiteFetchError, match="HTTP 404"),
        ):
            await parser.parse("https://portfolio.example.test/about?token=do-not-trace#bio")
    finally:
        await http_client.aclose()

    assert client.created[0]["inputs"] == {
        "trace_schema": "website.fetch.input.v1",
        "website_url": "https://portfolio.example.test/about",
    }
    assert client.updated[0]["outputs"] == {
        "trace_schema": "website.fetch.error.v1",
        "status": "failed",
        "error_type": "WebsiteFetchError",
        "reason": "website returned HTTP 404",
    }
    assert client.updated[0]["error"] == "website.fetch failed: website returned HTTP 404"


@pytest.mark.asyncio
async def test_failed_profile_extraction_trace_reports_safe_llm_error_shape() -> None:
    extractor = OpenAIProfileExtractor(
        client=cast(AsyncOpenAI, _InvalidStructuredClient()),
        model_name="openai/gpt-5.4-nano",
    )
    client = _LangSmithClientRecorder()

    with (
        tracing_context(
            enabled=True,
            client=cast(Client, client),
            project_name="job-notifier-test",
        ),
        pytest.raises(ProfileExtractionError),
    ):
        await extractor.extract_website("Applied AI Engineer")

    assert client.updated[0]["outputs"] == {
        "trace_schema": "profile.extract.error.v2",
        "status": "failed",
        "error_type": "ProfileExtractionError",
        "error_code": "structured_output_invalid",
        "error_origin": "llm_response_parsing",
        "cause_type": "ValueError",
        "detail": "LLM response did not match the required website profile schema",
        "model": "openai/gpt-5.4-nano",
        "retryable": False,
    }
    assert "raw invalid model output" not in json.dumps(client.updated[0], default=str)


def test_website_ingestion_trace_preserves_profile_extraction_error_shape() -> None:
    error = ProfileExtractionError(
        "website profile extraction failed",
        error_code="structured_output_invalid",
        error_origin="llm_response_parsing",
        detail="LLM response did not match the required website profile schema",
        model_name="openai/gpt-5.4-nano",
        retryable=False,
        cause_type="ValueError",
        http_status_code=502,
    )

    message, output = safe_website_ingestion_error(error)

    assert message == (
        "website ingestion failed: LLM response did not match the required website profile schema"
    )
    assert output == {
        "trace_schema": "website.ingest.error.v2",
        "status": "failed",
        "error_type": "ProfileExtractionError",
        "error_code": "structured_output_invalid",
        "error_origin": "llm_response_parsing",
        "cause_type": "ValueError",
        "detail": "LLM response did not match the required website profile schema",
        "model": "openai/gpt-5.4-nano",
        "retryable": False,
    }


def test_openai_usage_is_attached_without_prompt_or_response_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = _RunTreeRecorder()
    monkeypatch.setattr(
        "job_notifier.observability.usage.get_current_run_tree",
        lambda: recorder,
    )
    usage = ResponseUsage(
        input_tokens=10,
        input_tokens_details=InputTokensDetails(
            cached_tokens=3,
            cache_write_tokens=0,
        ),
        output_tokens=4,
        output_tokens_details=OutputTokensDetails(reasoning_tokens=2),
        total_tokens=14,
    )

    record_openai_usage(usage)

    assert recorder.usage_metadata == {
        "input_tokens": 10,
        "output_tokens": 4,
        "total_tokens": 14,
        "input_token_details": {"cache_read": 3},
        "output_token_details": {"reasoning": 2},
    }


def test_per_run_llm_usage_enforces_call_caps_and_estimates_cost() -> None:
    limits = CostGuardSettings(
        _env_file=None,
        max_llm_calls_per_run=1,
        max_llm_input_tokens_per_run=10,
        max_llm_output_tokens_per_run=5,
        input_cost_usd_per_million_tokens="2",
        output_cost_usd_per_million_tokens="10",
    )
    usage = ResponseUsage(
        input_tokens=10,
        input_tokens_details=InputTokensDetails(cached_tokens=0, cache_write_tokens=0),
        output_tokens=5,
        output_tokens_details=OutputTokensDetails(reasoning_tokens=0),
        total_tokens=15,
    )

    with collect_llm_usage(limits) as collector:
        record_llm_call_started()
        record_openai_usage(usage)
        record_llm_call_completed(duration_ms=250, failed=False)
        with pytest.raises(LLMUsageBudgetExceededError, match="call limit"):
            record_llm_call_started()
        snapshot = collector.snapshot()

    assert snapshot.calls == 1
    assert snapshot.errors == 0
    assert snapshot.duration_ms == 250
    assert snapshot.total_tokens == 15
    assert snapshot.estimated_cost_microusd == 70
    assert snapshot.budget_exceeded is True


@pytest.mark.asyncio
async def test_boundary_traces_redact_inputs_and_exception_messages() -> None:
    secret = "private@example.test authorization=secret"
    client = _LangSmithClientRecorder()

    with (
        tracing_context(
            enabled=True,
            client=cast(Client, client),
            project_name="job-notifier-test",
        ),
        pytest.raises(RuntimeError, match="authorization"),
    ):
        await _failing_boundary(secret)

    trace_payload = json.dumps(
        {"created": client.created, "updated": client.updated},
        default=str,
    )
    assert secret not in trace_payload
    assert client.created[0]["inputs"] == {"secret_provided": True}
    assert client.updated[0]["error"] == "test.boundary failed"
