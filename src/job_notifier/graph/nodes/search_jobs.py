"""Execute generated queries against the provider-neutral search service."""

from langgraph.runtime import Runtime

from job_notifier.domain.enums import ProviderSearchStatus
from job_notifier.domain.models import JobSearchRequest
from job_notifier.graph.artifacts import QuerySearchArtifacts
from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, with_warnings
from job_notifier.search.exceptions import AllProvidersFailedError
from job_notifier.search.targeting import resolve_provider_targets


async def search_jobs(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Search every bounded query while isolating all-provider failures per query."""
    context = runtime.context
    artifacts = context.artifacts
    started_at = context.clock()
    query_searches: list[QuerySearchArtifacts] = []
    raw_refs: list[str] = []
    warnings: list[str] = []
    any_provider_succeeded = False
    _, preferences = artifacts.require_profile()

    for query_index, query in enumerate(artifacts.queries):
        query_started_at = context.clock()
        try:
            result = await context.services.search.search_sources(
                JobSearchRequest(
                    user_id=context.user_id,
                    search_run_id=context.search_run_id,
                    query=query,
                    max_results=context.max_results_per_query,
                    country=context.country,
                    provider_targets=resolve_provider_targets(
                        preferences=preferences,
                        query=query,
                        query_index=query_index,
                    ),
                )
            )
            jobs = result.jobs
            outcomes = result.provider_outcomes
        except AllProvidersFailedError as error:
            jobs = ()
            outcomes = error.provider_outcomes
            warnings.append(f"all_providers_failed:{query.query_id}")
        except Exception:
            return fatal_update(
                state,
                "search",
                error_code="search_execution_failed",
                error_message="job-search execution could not be completed",
            )

        any_provider_succeeded = any_provider_succeeded or any(
            outcome.status is ProviderSearchStatus.SUCCESS for outcome in outcomes
        )
        for outcome in outcomes:
            if outcome.status is ProviderSearchStatus.FAILED:
                code = outcome.error_code or "provider_failed"
                artifacts.add_partial_failure(f"provider:{outcome.provider}:{code}")
                warnings.append(f"provider_failed:{outcome.provider}:{code}")
        query_searches.append(
            QuerySearchArtifacts(
                query=query,
                jobs=tuple(jobs),
                provider_outcomes=tuple(outcomes),
                started_at=query_started_at,
            )
        )
        raw_refs.extend(
            f"{query.query_id}:{job.provider}:{job.external_id or index}"
            for index, job in enumerate(jobs, start=1)
        )

    artifacts.query_searches = tuple(query_searches)
    completed_at = context.clock()
    if not any_provider_succeeded:
        update = fatal_update(
            state,
            "search",
            error_code="all_providers_failed",
            error_message="all enabled job-search providers failed",
        )
        update["warnings"] = [*state.get("warnings", []), *warnings]
        update["raw_job_refs"] = raw_refs
        update["search_started_at"] = started_at.isoformat()
        update["search_completed_at"] = completed_at.isoformat()
        return update
    return with_warnings(
        state,
        "search",
        *warnings,
        raw_job_refs=raw_refs,
        search_started_at=started_at.isoformat(),
        search_completed_at=completed_at.isoformat(),
    )
