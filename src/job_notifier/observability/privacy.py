"""Privacy-safe LangSmith input and output projections."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Protocol, cast
from urllib.parse import urlsplit, urlunsplit

from job_notifier.domain.models import (
    CandidateProfile,
    JobSearchRequest,
    ProfileFacts,
    RawJob,
    SearchQuery,
)
from job_notifier.domain.scoring import JobMatchScore

_TRACE_SCHEMA_KEY = "trace_schema"
_INCLUDE_PROVIDER_SEARCH_CONTENT = ContextVar(
    "include_provider_search_content",
    default=False,
)


class _ProfileExtractionFailure(Protocol):
    error_code: str
    error_origin: str
    cause_type: str | None
    detail: str
    model_name: str | None
    retryable: bool
    provider_status_code: int | None


def safe_trace_payload(schema: str, **values: object) -> dict[str, object]:
    """Mark one already-redacted projection for the client-level allowlist."""
    return {_TRACE_SCHEMA_KEY: schema, **values}


def retain_safe_trace_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Retain only projections explicitly marked safe by this module."""
    schema = payload.get(_TRACE_SCHEMA_KEY)
    return payload if isinstance(schema, str) and schema else {}


@contextmanager
def provider_search_content_tracing(*, enabled: bool) -> Iterator[None]:
    """Apply the per-run opt-in for query text and bounded job metadata."""
    token = _INCLUDE_PROVIDER_SEARCH_CONTENT.set(enabled)
    try:
        yield
    finally:
        _INCLUDE_PROVIDER_SEARCH_CONTENT.reset(token)


def profile_metadata(profile: CandidateProfile) -> dict[str, object]:
    """Describe a profile without tracing professional text or contact data."""
    return {
        "profile_id": str(profile.profile_id),
        "profile_version": profile.version,
        "skill_count": len(profile.skills),
        "experience_count": len(profile.experience),
        "source_count": len(profile.source_ids),
    }


def safe_profile_extraction_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Replace resume or website text with its character count."""
    text = inputs.get("text")
    return safe_trace_payload(
        "profile.extract.input.v1",
        text_characters=len(text) if isinstance(text, str) else 0,
    )


def safe_profile_extraction_output(output: object) -> dict[str, object]:
    """Summarize extracted facts without tracing their values."""
    if output is None:
        return {}
    safe_error = _trace_payload_with_schemas(
        output,
        {"profile.extract.error.v1", "profile.extract.error.v2"},
    )
    if safe_error is not None:
        return safe_error
    if not isinstance(output, ProfileFacts):
        return safe_trace_payload("profile.extract.output.v1", status="failed")
    return safe_trace_payload(
        "profile.extract.output.v1",
        status="success",
        skill_count=len(output.skills),
        technology_count=len(output.technologies),
        experience_count=len(output.experience),
        education_count=len(output.education),
        certification_count=len(output.certifications),
    )


def safe_profile_extraction_error(
    error: Exception,
) -> tuple[str, dict[str, object]]:
    """Expose classified extraction diagnostics without raw model output."""
    if type(error).__name__ == "ProfileExtractionError":
        failure = cast(_ProfileExtractionFailure, error)
        detail = failure.detail
        values = _profile_extraction_trace_values(failure)
    else:
        detail = "Unexpected profile extraction failure"
        values = {
            "error_type": "UnexpectedError",
            "error_code": "unexpected_profile_extraction_error",
            "error_origin": "application",
            "cause_type": type(error).__name__,
            "detail": detail,
            "model": None,
            "retryable": False,
        }
    return (
        f"profile extraction failed: {detail}",
        safe_trace_payload(
            "profile.extract.error.v2",
            status="failed",
            **values,
        ),
    )


def safe_query_generation_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Keep profile counts and query bounds while removing query-generation content."""
    profile = inputs.get("profile")
    safe_profile = profile_metadata(profile) if isinstance(profile, CandidateProfile) else {}
    return safe_trace_payload(
        "query.generate.input.v1",
        **safe_profile,
        max_queries=inputs.get("max_queries"),
    )


def safe_query_generation_output(output: object) -> dict[str, object]:
    """Record generated query identifiers and count, never terms or rationale."""
    queries = _sequence(output, SearchQuery)
    return safe_trace_payload(
        "query.generate.output.v1",
        query_count=len(queries),
        query_ids=[str(query.query_id) for query in queries],
    )


def safe_job_score_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Identify a scoring operation without profile or job-description content."""
    profile = inputs.get("profile")
    job = inputs.get("job")
    safe_profile = profile_metadata(profile) if isinstance(profile, CandidateProfile) else {}
    return safe_trace_payload(
        "job.score.input.v1",
        **safe_profile,
        job_id=str(getattr(job, "id", "")),
        job_source=getattr(job, "source", None),
    )


def safe_job_score_output(output: object) -> dict[str, object]:
    """Retain score/version metadata while dropping narrative explanations."""
    if not isinstance(output, JobMatchScore):
        return safe_trace_payload("job.score.output.v1", status="failed")
    return safe_trace_payload(
        "job.score.output.v1",
        status="success",
        total_score=output.total_score,
        recommendation=output.recommendation.value,
        model_name=output.model_name,
        prompt_version=output.prompt_version,
        scoring_policy_version=output.scoring_policy_version,
    )


def safe_scoring_task_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Project a single scoring task to job and profile identifiers."""
    return safe_job_score_inputs(inputs)


def safe_scoring_task_output(output: object) -> dict[str, object]:
    """Describe a successful or isolated scoring result without narrative content."""
    job = getattr(output, "job", None)
    score = getattr(output, "score", None)
    if job is not None and isinstance(score, JobMatchScore):
        return safe_trace_payload(
            "job.score_task.output.v1",
            job_id=str(getattr(job, "id", "")),
            status="success",
            total_score=score.total_score,
        )
    job_id = getattr(output, "job_id", None)
    error_code = getattr(output, "error_code", None)
    if job_id is not None and isinstance(error_code, str):
        return safe_trace_payload(
            "job.score_task.output.v1",
            job_id=str(job_id),
            status="failed",
            error_code=error_code,
        )
    return safe_trace_payload("job.score_task.output.v1", status="failed")


def safe_provider_search_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Project provider requests, including search text only when explicitly enabled."""
    request = inputs.get("request")
    if not isinstance(request, JobSearchRequest):
        return safe_trace_payload("provider.search.input.v1", status="invalid_request")
    if _INCLUDE_PROVIDER_SEARCH_CONTENT.get():
        return safe_trace_payload(
            "provider.search.input.v2",
            user_id=str(request.user_id),
            search_run_id=str(request.search_run_id),
            query_id=str(request.query.query_id),
            query=request.query.terms,
            target_title=request.query.target_title,
            location=request.query.location,
            remote_only=request.query.remote_only,
            max_results=request.max_results,
            country=request.country,
        )
    return safe_trace_payload(
        "provider.search.input.v1",
        user_id=str(request.user_id),
        search_run_id=str(request.search_run_id),
        query_id=str(request.query.query_id),
        max_results=request.max_results,
        country=request.country,
    )


def safe_provider_search_output(output: object) -> dict[str, object]:
    """Record counts, with bounded safe listing summaries only when explicitly enabled."""
    jobs = (
        tuple(item for item in output if isinstance(item, RawJob))
        if isinstance(output, Sequence) and not isinstance(output, (str, bytes))
        else ()
    )
    provider = getattr(jobs[0], "provider", None) if jobs else None
    if _INCLUDE_PROVIDER_SEARCH_CONTENT.get():
        return safe_trace_payload(
            "provider.search.output.v2",
            job_count=len(jobs),
            provider=provider,
            jobs=[_safe_raw_job_summary(job) for job in jobs[:50]],
            jobs_truncated=len(jobs) > 50,
        )
    return safe_trace_payload(
        "provider.search.output.v1",
        job_count=len(jobs),
        provider=provider,
    )


def safe_provider_search_error(error: Exception) -> tuple[str, dict[str, object]]:
    """Expose provider failure classification without response bodies or credentials."""
    error_types = {error_type.__name__ for error_type in type(error).__mro__}
    if "ProviderTimeoutError" in error_types:
        error_code = "provider_timeout"
        retryable = True
        detail = str(error)
    elif "ProviderRequestError" in error_types:
        error_code = "provider_request_error"
        retryable = True
        detail = str(error)
    elif "ProviderResponseError" in error_types:
        error_code = "provider_response_error"
        retryable = False
        detail = str(error)
    else:
        error_code = "unexpected_provider_error"
        retryable = False
        detail = "Unexpected provider search failure"
    return (
        f"provider search failed: {detail}",
        safe_trace_payload(
            "provider.search.error.v1",
            status="failed",
            error_type=type(error).__name__,
            error_code=error_code,
            detail=detail,
            retryable=retryable,
        ),
    )


def safe_website_fetch_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Trace a canonical website URL without credentials, query, fragment, or content."""
    return safe_trace_payload(
        "website.fetch.input.v1",
        website_url=_safe_website_url(inputs.get("url")),
    )


def safe_website_fetch_output(output: object) -> dict[str, object]:
    """Retain bounded fetch diagnostics without URLs, HTML, or extracted text."""
    if output is None:
        return {}
    safe_error = _trace_payload_with_schema(output, "website.fetch.error.v1")
    if safe_error is not None:
        return safe_error
    return safe_trace_payload(
        "website.fetch.output.v1",
        status="success",
        source_url=_safe_website_url(getattr(output, "source_url", None)),
        final_url=_safe_website_url(getattr(output, "final_url", None)),
        http_status=getattr(output, "http_status", None),
        parser_version=getattr(output, "parser_version", None),
        text_characters=len(getattr(output, "text", "")),
    )


def safe_website_fetch_error(error: Exception) -> tuple[str, dict[str, object]]:
    """Expose controlled website failure reasons without response bodies or target secrets."""
    if type(error).__name__ == "WebsiteFetchError":
        reason = str(error)
        error_type = type(error).__name__
    else:
        reason = "unexpected website fetch failure"
        error_type = "UnexpectedError"
    return (
        f"website.fetch failed: {reason}",
        safe_trace_payload(
            "website.fetch.error.v1",
            status="failed",
            error_type=error_type,
            reason=reason,
        ),
    )


def safe_website_ingestion_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Identify one website ingestion while dropping persistence and page content."""
    return safe_trace_payload(
        "website.ingest.input.v1",
        user_id=str(inputs.get("user_id", "")),
        website_url=_safe_website_url(inputs.get("website_url")),
    )


def safe_website_ingestion_output(output: object) -> dict[str, object]:
    """Describe the source result used to correlate fetch and extraction children."""
    if output is None:
        return {}
    safe_error = _trace_payload_with_schemas(
        output,
        {"website.ingest.error.v1", "website.ingest.error.v2"},
    )
    if safe_error is not None:
        return safe_error
    if not isinstance(output, tuple) or len(output) != 2:
        return safe_trace_payload("website.ingest.output.v1", status="failed")
    source_id, reused = output
    return safe_trace_payload(
        "website.ingest.output.v1",
        status="success",
        source_id=str(source_id),
        reused=bool(reused),
    )


def safe_website_ingestion_error(error: Exception) -> tuple[str, dict[str, object]]:
    """Expose only controlled personalization error types and messages."""
    if type(error).__name__ == "ProfileExtractionError":
        failure = cast(_ProfileExtractionFailure, error)
        return (
            f"website ingestion failed: {failure.detail}",
            safe_trace_payload(
                "website.ingest.error.v2",
                status="failed",
                **_profile_extraction_trace_values(failure),
            ),
        )
    if type(error).__name__ in {
        "PersonalizationError",
        "ProfileMergeError",
        "WebsiteFetchError",
    }:
        reason = str(error)
        error_type = type(error).__name__
    else:
        reason = "unexpected website ingestion failure"
        error_type = "UnexpectedError"
    return (
        f"website ingestion failed: {reason}",
        safe_trace_payload(
            "website.ingest.error.v1",
            status="failed",
            error_type=error_type,
            reason=reason,
        ),
    )


def safe_notification_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Identify a notification operation without destination or rendered content."""
    selected = inputs.get("selected_jobs")
    jobs = (
        tuple(item for item in selected if getattr(item, "job", None) is not None)
        if isinstance(selected, Sequence)
        else ()
    )
    return safe_trace_payload(
        "notification.send.input.v1",
        user_id=str(inputs.get("user_id", "")),
        search_run_id=str(inputs.get("search_run_id", "")),
        job_ids=[str(getattr(item.job, "id", "")) for item in jobs],
        job_count=len(jobs),
    )


def safe_notification_output(output: object) -> dict[str, object]:
    """Record idempotent delivery counts without channel content."""
    notification_ids = getattr(output, "notification_ids", ())
    return safe_trace_payload(
        "notification.send.output.v1",
        notification_ids=[str(item) for item in notification_ids],
        sent_count=getattr(output, "sent_count", 0),
        already_sent=getattr(output, "already_sent", False),
    )


def safe_graph_output(output: object) -> dict[str, object]:
    """Reduce graph output to status and aggregate reference counts."""
    state = output if isinstance(output, dict) else {}
    payload = safe_trace_payload(
        "job_search.output.v1",
        status=state.get("status"),
        query_count=len(state.get("generated_queries", ())),
        normalized_job_count=len(state.get("normalized_job_ids", ())),
        selected_job_count=len(state.get("selected_job_ids", ())),
        notification_count=len(state.get("notification_ids", ())),
        error_code=state.get("error_code"),
    )
    for key in ("error_stage", "error_type", "error_reason"):
        value = state.get(key)
        if isinstance(value, str) and value:
            payload[key] = value
    return payload


def _safe_website_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value.strip())
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        return None
    scheme = parsed.scheme.casefold()
    if scheme not in {"http", "https"} or not host:
        return None
    display_host = f"[{host}]" if ":" in host else host
    default_port = 443 if scheme == "https" else 80
    netloc = display_host if port in {None, default_port} else f"{display_host}:{port}"
    return urlunsplit((scheme, netloc, parsed.path or "/", "", ""))


def _safe_raw_job_summary(job: RawJob) -> dict[str, object]:
    return {
        "provider": job.provider,
        "external_id": job.external_id,
        "title": job.title,
        "company_name": job.company_name,
        "country": job.country,
        "location": job.location,
        "remote_type": getattr(job.remote_type, "value", None),
        "employment_type": getattr(job.employment_type, "value", None),
        "posted_at": job.posted_at.isoformat() if job.posted_at is not None else None,
        "url": _safe_website_url(job.url),
    }


def _trace_payload_with_schema(
    value: object,
    schema: str,
) -> dict[str, object] | None:
    if not isinstance(value, dict) or value.get(_TRACE_SCHEMA_KEY) != schema:
        return None
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _trace_payload_with_schemas(
    value: object,
    schemas: set[str],
) -> dict[str, object] | None:
    if not isinstance(value, dict) or value.get(_TRACE_SCHEMA_KEY) not in schemas:
        return None
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _profile_extraction_trace_values(
    error: _ProfileExtractionFailure,
) -> dict[str, object]:
    values: dict[str, object] = {
        "error_type": type(error).__name__,
        "error_code": error.error_code,
        "error_origin": error.error_origin,
        "cause_type": error.cause_type,
        "detail": error.detail,
        "model": error.model_name,
        "retryable": error.retryable,
    }
    if error.provider_status_code is not None:
        values["provider_status_code"] = error.provider_status_code
    return values


def _sequence(value: object, item_type: type[SearchQuery]) -> tuple[SearchQuery, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return ()
    return tuple(item for item in value if isinstance(item, item_type))
