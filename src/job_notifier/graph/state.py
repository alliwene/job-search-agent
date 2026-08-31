"""Small, JSON-safe state schema for the reusable job-search graph."""

from typing import cast

from typing_extensions import TypedDict


class JobSearchState(TypedDict, total=False):
    """References, counters, routing status, and warnings for one graph run."""

    profile_id: str
    profile_version: int
    generated_queries: list[dict[str, object]]
    raw_job_refs: list[str]
    normalized_job_ids: list[str]
    candidate_job_ids: list[str]
    scored_job_ids: list[str]
    selected_job_ids: list[str]
    notification_ids: list[str]
    search_started_at: str
    search_completed_at: str
    completed_at: str
    completed_nodes: list[str]
    warnings: list[str]
    status: str
    error_code: str
    error_message: str
    error_stage: str
    error_type: str
    error_reason: str
    persisted: bool
    notification_status: str


def node_update(state: JobSearchState, node: str, **values: object) -> JobSearchState:
    """Return a typed partial update that records deterministic graph progress."""
    update: JobSearchState = {
        "completed_nodes": [*state.get("completed_nodes", []), node],
    }
    update.update(cast("JobSearchState", values))
    return update


def with_warnings(
    state: JobSearchState,
    node: str,
    *warnings: str,
    **values: object,
) -> JobSearchState:
    """Return a node update with stable warnings appended once."""
    combined = list(state.get("warnings", []))
    for warning in warnings:
        if warning not in combined:
            combined.append(warning)
    return node_update(state, node, warnings=combined, **values)


def fatal_update(
    state: JobSearchState,
    node: str,
    *,
    error_code: str,
    error_message: str,
) -> JobSearchState:
    """Return a sanitized fatal-error update without exposing boundary details."""
    return node_update(
        state,
        node,
        status="failed",
        error_code=error_code,
        error_message=error_message,
    )
