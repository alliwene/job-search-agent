"""Pure conditional routing decisions for the reusable graph."""

from job_notifier.graph.state import JobSearchState


def after_profile(state: JobSearchState) -> str:
    """Stop when the owning profile cannot be resolved."""
    return "finalize" if state.get("error_code") else "generate_queries"


def after_queries(state: JobSearchState) -> str:
    """Persist a failed run when planning fails after profile resolution."""
    return "persist" if state.get("error_code") else "search"


def after_search(state: JobSearchState) -> str:
    """Preserve all-provider failure evidence but stop on incomplete search execution."""
    error_code = state.get("error_code")
    if error_code and error_code != "all_providers_failed":
        return "finalize"
    return "normalize"


def after_normalize(state: JobSearchState) -> str:
    """Continue only when normalized artifacts are complete."""
    return "finalize" if state.get("error_code") == "normalization_failed" else "deduplicate"


def after_deduplicate(state: JobSearchState) -> str:
    """Continue only when canonical job identity is complete."""
    return "finalize" if state.get("error_code") == "deduplication_failed" else "filter"


def after_filter(state: JobSearchState) -> str:
    """Continue only when every canonical job has a filter decision."""
    return "finalize" if state.get("error_code") == "hard_filter_failed" else "score"


def after_score(state: JobSearchState) -> str:
    """Continue only when scoring completed with isolated per-job outcomes."""
    return "finalize" if state.get("error_code") == "scoring_failed" else "rank_select"


def after_selection(state: JobSearchState) -> str:
    """Persist only complete ranking artifacts."""
    return "finalize" if state.get("error_code") == "ranking_failed" else "persist"


def after_persist(state: JobSearchState) -> str:
    """Notify only selected jobs whose history is already durable."""
    if not state.get("persisted"):
        return "finalize"
    return "notify" if state.get("selected_job_ids") else "finalize"
