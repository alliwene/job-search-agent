"""Privacy-safe LangSmith input and output projections."""

from collections.abc import Sequence
from typing import Any

from job_notifier.domain.models import (
    CandidateProfile,
    JobSearchRequest,
    ProfileFacts,
    SearchQuery,
)
from job_notifier.domain.scoring import JobMatchScore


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
    return {"text_characters": len(text) if isinstance(text, str) else 0}


def safe_profile_extraction_output(output: object) -> dict[str, object]:
    """Summarize extracted facts without tracing their values."""
    if not isinstance(output, ProfileFacts):
        return {"status": "failed"}
    return {
        "skill_count": len(output.skills),
        "technology_count": len(output.technologies),
        "experience_count": len(output.experience),
        "education_count": len(output.education),
        "certification_count": len(output.certifications),
    }


def safe_query_generation_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Keep profile counts and query bounds while removing query-generation content."""
    profile = inputs.get("profile")
    safe_profile = profile_metadata(profile) if isinstance(profile, CandidateProfile) else {}
    return {**safe_profile, "max_queries": inputs.get("max_queries")}


def safe_query_generation_output(output: object) -> dict[str, object]:
    """Record generated query identifiers and count, never terms or rationale."""
    queries = _sequence(output, SearchQuery)
    return {
        "query_count": len(queries),
        "query_ids": [str(query.query_id) for query in queries],
    }


def safe_job_score_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Identify a scoring operation without profile or job-description content."""
    profile = inputs.get("profile")
    job = inputs.get("job")
    safe_profile = profile_metadata(profile) if isinstance(profile, CandidateProfile) else {}
    return {
        **safe_profile,
        "job_id": str(getattr(job, "id", "")),
        "job_source": getattr(job, "source", None),
    }


def safe_job_score_output(output: object) -> dict[str, object]:
    """Retain score/version metadata while dropping narrative explanations."""
    if not isinstance(output, JobMatchScore):
        return {"status": "failed"}
    return {
        "total_score": output.total_score,
        "recommendation": output.recommendation.value,
        "model_name": output.model_name,
        "prompt_version": output.prompt_version,
        "scoring_policy_version": output.scoring_policy_version,
    }


def safe_scoring_task_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Project a single scoring task to job and profile identifiers."""
    return safe_job_score_inputs(inputs)


def safe_scoring_task_output(output: object) -> dict[str, object]:
    """Describe a successful or isolated scoring result without narrative content."""
    job = getattr(output, "job", None)
    score = getattr(output, "score", None)
    if job is not None and isinstance(score, JobMatchScore):
        return {
            "job_id": str(getattr(job, "id", "")),
            "status": "success",
            "total_score": score.total_score,
        }
    job_id = getattr(output, "job_id", None)
    error_code = getattr(output, "error_code", None)
    if job_id is not None and isinstance(error_code, str):
        return {
            "job_id": str(job_id),
            "status": "failed",
            "error_code": error_code,
        }
    return {"status": "failed"}


def safe_provider_search_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Project provider requests without search terms, titles, or locations."""
    request = inputs.get("request")
    if not isinstance(request, JobSearchRequest):
        return {"status": "invalid_request"}
    return {
        "user_id": str(request.user_id),
        "search_run_id": str(request.search_run_id),
        "query_id": str(request.query.query_id),
        "max_results": request.max_results,
        "country": request.country,
    }


def safe_provider_search_output(output: object) -> dict[str, object]:
    """Record only the number and provider identity of returned listings."""
    jobs = output if isinstance(output, Sequence) and not isinstance(output, (str, bytes)) else ()
    provider = getattr(jobs[0], "provider", None) if jobs else None
    return {"job_count": len(jobs), "provider": provider}


def safe_website_fetch_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Avoid tracing personal website URLs and page content."""
    return {"website_count": 1 if inputs.get("url") else 0}


def safe_website_fetch_output(output: object) -> dict[str, object]:
    """Retain bounded fetch diagnostics without URLs, HTML, or extracted text."""
    return {
        "http_status": getattr(output, "http_status", None),
        "parser_version": getattr(output, "parser_version", None),
        "text_characters": len(getattr(output, "text", "")),
    }


def safe_notification_inputs(inputs: dict[str, Any]) -> dict[str, object]:
    """Identify a notification operation without destination or rendered content."""
    selected = inputs.get("selected_jobs")
    jobs = (
        tuple(item for item in selected if getattr(item, "job", None) is not None)
        if isinstance(selected, Sequence)
        else ()
    )
    return {
        "user_id": str(inputs.get("user_id", "")),
        "search_run_id": str(inputs.get("search_run_id", "")),
        "job_ids": [str(getattr(item.job, "id", "")) for item in jobs],
        "job_count": len(jobs),
    }


def safe_notification_output(output: object) -> dict[str, object]:
    """Record idempotent delivery counts without channel content."""
    notification_ids = getattr(output, "notification_ids", ())
    return {
        "notification_ids": [str(item) for item in notification_ids],
        "sent_count": getattr(output, "sent_count", 0),
        "already_sent": getattr(output, "already_sent", False),
    }


def safe_graph_output(output: object) -> dict[str, object]:
    """Reduce graph output to status and aggregate reference counts."""
    state = output if isinstance(output, dict) else {}
    return {
        "status": state.get("status"),
        "query_count": len(state.get("generated_queries", ())),
        "normalized_job_count": len(state.get("normalized_job_ids", ())),
        "selected_job_count": len(state.get("selected_job_ids", ())),
        "notification_count": len(state.get("notification_ids", ())),
        "error_code": state.get("error_code"),
    }


def _sequence(value: object, item_type: type[SearchQuery]) -> tuple[SearchQuery, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return ()
    return tuple(item for item in value if isinstance(item, item_type))
