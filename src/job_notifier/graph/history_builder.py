"""Assemble the Phase 5 persistence aggregate from run-scoped graph artifacts."""

from datetime import timedelta

from job_notifier.domain.enums import SearchRunStatus
from job_notifier.domain.history import (
    JobEvaluation,
    JobFilterRecord,
    JobObservation,
    SearchHistory,
    SearchProviderRun,
    SearchQueryRecord,
)
from job_notifier.domain.models import SearchRun

from .context import RunContext
from .state import JobSearchState


def build_search_history(state: JobSearchState, context: RunContext) -> SearchHistory:
    """Build one internally consistent, transaction-ready running search history."""
    artifacts = context.artifacts
    profile, _ = artifacts.require_profile()
    created_at = artifacts.queries_created_at or context.started_at
    queries = tuple(
        SearchQueryRecord(
            user_id=context.user_id,
            search_run_id=context.search_run_id,
            query=query,
            created_at=created_at,
        )
        for query in artifacts.queries
    )

    provider_runs = []
    provider_run_ids = {}
    for search in artifacts.query_searches:
        for outcome in search.provider_outcomes:
            provider_run_id = context.uuid_factory()
            provider_run_ids[(search.query.query_id, outcome.provider)] = provider_run_id
            provider_runs.append(
                SearchProviderRun(
                    id=provider_run_id,
                    user_id=context.user_id,
                    search_run_id=context.search_run_id,
                    search_query_id=search.query.query_id,
                    provider=outcome.provider,
                    status=outcome.status,
                    jobs_received=outcome.jobs_received,
                    duration_ms=outcome.duration_ms,
                    started_at=search.started_at,
                    completed_at=search.started_at + timedelta(milliseconds=outcome.duration_ms),
                    error_code=outcome.error_code,
                )
            )

    deduplication = artifacts.deduplication
    canonical_jobs = deduplication.jobs if deduplication is not None else ()
    duplicate_by_occurrence_index = (
        {match.occurrence_index: match for match in deduplication.duplicates}
        if deduplication is not None
        else {}
    )
    observations = []
    observed_at = context.clock()
    for occurrence_index, occurrence in enumerate(artifacts.normalized_job_occurrences):
        job = occurrence.job
        query_id = occurrence.query_id
        provider_run_id = provider_run_ids[(query_id, job.source)]
        duplicate = duplicate_by_occurrence_index.get(occurrence_index)
        observations.append(
            JobObservation(
                id=context.uuid_factory(),
                user_id=context.user_id,
                search_run_id=context.search_run_id,
                search_query_id=query_id,
                provider_run_id=provider_run_id,
                job_id=duplicate.canonical_job_id if duplicate is not None else job.id,
                observed_job=job,
                observed_at=observed_at,
                duplicate_reason=duplicate.reason if duplicate is not None else None,
                matched_historical=(
                    duplicate.matched_historical if duplicate is not None else False
                ),
            )
        )

    recorded_at = context.clock()
    filter_results = tuple(
        JobFilterRecord(
            id=context.uuid_factory(),
            user_id=context.user_id,
            search_run_id=context.search_run_id,
            job_id=decision.job.id,
            result=decision.result,
            filtered_at=recorded_at,
        )
        for decision in artifacts.filter_decisions
    )
    selected_ids = {item.job.id for item in artifacts.selected_jobs}
    evaluations = tuple(
        JobEvaluation(
            id=context.uuid_factory(),
            user_id=context.user_id,
            search_run_id=context.search_run_id,
            profile_id=profile.profile_id,
            profile_version=profile.version,
            job_id=item.job.id,
            score=item.score,
            rank=rank,
            selected=item.job.id in selected_ids,
            evaluated_at=recorded_at,
        )
        for rank, item in enumerate(artifacts.ranked_jobs, start=1)
    )
    run = SearchRun(
        id=context.search_run_id,
        user_id=context.user_id,
        schedule_id=context.schedule_id,
        profile_id=profile.profile_id,
        profile_version=profile.version,
        trigger_type=context.trigger_type,
        started_at=context.started_at,
        status=SearchRunStatus.RUNNING,
        queries_generated=len(queries),
        jobs_received=sum(item.jobs_received for item in provider_runs),
        jobs_normalized=len(observations),
        jobs_duplicate=len(duplicate_by_occurrence_index),
        jobs_filtered_out=sum(not item.result.accepted for item in filter_results),
        jobs_scored=len(evaluations),
        jobs_selected=len(selected_ids),
        graph_version=context.graph_version,
        configuration_version=context.configuration_version,
        langsmith_trace_id=(
            str(context.langsmith_trace_id) if context.langsmith_trace_id is not None else None
        ),
        error_code=state.get("error_code"),
        error_message=state.get("error_message"),
    )
    return SearchHistory(
        run=run,
        queries=queries,
        provider_runs=tuple(provider_runs),
        canonical_jobs=canonical_jobs,
        observations=tuple(observations),
        filter_results=filter_results,
        evaluations=evaluations,
    )
