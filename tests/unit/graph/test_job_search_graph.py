"""Routing tests for the compiled reusable LangGraph workflow."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

import pytest

from job_notifier.domain.enums import JobRecommendation, SearchRunStatus, TriggerType
from job_notifier.domain.history import SearchHistory
from job_notifier.domain.jobs import (
    JobPosting,
    JobSearchRequest,
    RawJob,
    SearchPreferences,
    SearchQuery,
)
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.domain.runs import SearchRun
from job_notifier.domain.scoring import JobMatchScore
from job_notifier.graph import (
    NotificationDispatch,
    ProfileSnapshot,
    RunContext,
    ServiceContainer,
    graph,
)
from job_notifier.graph.state import JobSearchState
from job_notifier.scoring.exceptions import JobScoringError
from job_notifier.scoring.filtering import HardFilter
from job_notifier.scoring.models import ScoringPolicy
from job_notifier.scoring.service import JobScoringService
from job_notifier.search.exceptions import ProviderRequestError
from job_notifier.search.normalization import JobNormalizer
from job_notifier.search.registry import ProviderRegistration, ProviderRegistry
from job_notifier.search.service import JobSearchService

_NOW = datetime(2026, 8, 29, 12, 0, tzinfo=UTC)
_USER_ID = UUID(int=1)
_PROFILE_ID = UUID(int=2)
_QUERY_ID = UUID(int=3)
_NOTIFICATION_ID = UUID(int=4)
_COMPONENT_MAXIMA = (30, 20, 15, 10, 10, 5, 5, 5)


class _ProfileLoader:
    def __init__(
        self,
        *,
        preferences: SearchPreferences | None = None,
        error: Exception | None = None,
    ) -> None:
        self._preferences = preferences or SearchPreferences(minimum_match_score=75)
        self._error = error

    async def load(self, *, user_id: UUID) -> ProfileSnapshot:
        if self._error is not None:
            raise self._error
        return ProfileSnapshot(
            profile=CandidateProfile(
                profile_id=_PROFILE_ID,
                user_id=user_id,
                version=2,
                current_titles=("Applied AI Engineer",),
                skills=("Python",),
            ),
            preferences=self._preferences,
        )


class _QueryGenerator:
    def __init__(self, queries: tuple[SearchQuery, ...] | None = None) -> None:
        self._queries = queries or (
            SearchQuery(
                query_id=_QUERY_ID,
                terms="Applied AI Engineer Python",
                target_title="Applied AI Engineer",
                rationale="Matches explicit preferences.",
            ),
        )

    async def generate(
        self,
        *,
        profile: CandidateProfile,
        preferences: SearchPreferences,
        max_queries: int,
    ) -> tuple[SearchQuery, ...]:
        del profile, preferences, max_queries
        return self._queries


class _Provider:
    def __init__(
        self,
        name: str,
        *,
        jobs: Sequence[RawJob] = (),
        error: Exception | None = None,
    ) -> None:
        self._name = name
        self._jobs = tuple(jobs)
        self._error = error

    @property
    def name(self) -> str:
        return self._name

    async def search(self, request: JobSearchRequest) -> Sequence[RawJob]:
        del request
        if self._error is not None:
            raise self._error
        return self._jobs


class _Scorer:
    def __init__(
        self,
        scores: dict[str, int] | None = None,
        *,
        failures: frozenset[str] = frozenset(),
    ) -> None:
        self._scores = scores or {}
        self._failures = failures
        self.calls: list[str] = []

    @property
    def scorer_version(self) -> str:
        return "fake-v1"

    @property
    def model_name(self) -> str:
        return "fake-model"

    async def score(
        self,
        *,
        profile: CandidateProfile,
        preferences: SearchPreferences,
        job: JobPosting,
        policy: ScoringPolicy,
    ) -> JobMatchScore:
        del profile, preferences, policy
        key = job.external_id or job.canonical_key
        self.calls.append(key)
        if key in self._failures:
            raise JobScoringError("deterministic fake scoring failure")
        return _score(self._scores.get(key, 85))


class _HistoryStore:
    def __init__(self, *, error: Exception | None = None) -> None:
        self._error = error
        self.histories: list[SearchHistory] = []
        self.final_runs: list[SearchRun] = []

    async def persist(self, history: SearchHistory) -> None:
        if self._error is not None:
            raise self._error
        assert history.run.status is SearchRunStatus.RUNNING
        self.histories.append(history)

    async def update_run(self, run: SearchRun) -> SearchRun:
        validated = SearchRun.model_validate(run.model_dump())
        self.final_runs.append(validated)
        return validated


class _Notifications:
    def __init__(self, dispatch: NotificationDispatch) -> None:
        self._dispatch = dispatch
        self.calls = 0

    async def notify(
        self,
        *,
        user_id: UUID,
        search_run_id: UUID,
        selected_jobs: Sequence[object],
    ) -> NotificationDispatch:
        del user_id, search_run_id
        assert selected_jobs
        self.calls += 1
        return self._dispatch


def _raw(
    external_id: str,
    *,
    provider: str = "working",
    company: str = "Example Corp",
) -> RawJob:
    return RawJob(
        provider=provider,
        external_id=external_id,
        external_id_is_stable=True,
        title=f"Applied AI Engineer {external_id}",
        company_name=company,
        country="GB",
        location="Remote",
        description="Build reliable Python AI systems.",
        url=f"https://{provider}.example.test/jobs/{external_id}",
        posted_at=_NOW,
    )


def _score(total: int) -> JobMatchScore:
    remaining = total
    components: list[int] = []
    for maximum in _COMPONENT_MAXIMA:
        component = min(remaining, maximum)
        components.append(component)
        remaining -= component
    assert remaining == 0
    recommendation = (
        JobRecommendation.STRONG_APPLY
        if total >= 90
        else JobRecommendation.APPLY
        if total >= 80
        else JobRecommendation.CONSIDER
        if total >= 70
        else JobRecommendation.SKIP
    )
    return JobMatchScore(
        total_score=total,
        skills_score=components[0],
        experience_score=components[1],
        title_score=components[2],
        seniority_score=components[3],
        industry_score=components[4],
        location_score=components[5],
        compensation_score=components[6],
        trajectory_score=components[7],
        recommendation=recommendation,
        explanation="Deterministic fake score.",
        model_name="fake-model",
        prompt_version="score_job_v1",
        scoring_policy_version="scoring-v1",
    )


async def _invoke(
    *,
    providers: Sequence[_Provider],
    preferences: SearchPreferences | None = None,
    scores: dict[str, int] | None = None,
    scoring_failures: frozenset[str] = frozenset(),
    profile_error: Exception | None = None,
    notifications: _Notifications | None = None,
    queries: tuple[SearchQuery, ...] | None = None,
    history_error: Exception | None = None,
    run_id: int = 100,
    langsmith_trace_id: UUID | None = None,
) -> tuple[JobSearchState, _HistoryStore, _Scorer]:
    history = _HistoryStore(error=history_error)
    scorer = _Scorer(scores, failures=scoring_failures)
    search = JobSearchService(
        registry=ProviderRegistry(
            tuple(
                ProviderRegistration(provider=provider, priority=index)
                for index, provider in enumerate(providers)
            )
        ),
        normalizer=JobNormalizer(clock=lambda: _NOW),
    )
    scoring = JobScoringService(
        scorer=scorer,
        hard_filter=HardFilter(clock=lambda: _NOW),
        policy=ScoringPolicy(version="scoring-v1"),
    )
    context = RunContext(
        user_id=_USER_ID,
        search_run_id=UUID(int=run_id),
        schedule_id=None,
        trigger_type=TriggerType.MANUAL,
        services=ServiceContainer(
            profiles=_ProfileLoader(preferences=preferences, error=profile_error),
            query_generator=_QueryGenerator(queries),
            search=search,
            scoring=scoring,
            history=history,
            notifications=notifications,
        ),
        started_at=_NOW,
        langsmith_trace_id=langsmith_trace_id,
        clock=lambda: _NOW,
    )
    result = await graph.ainvoke({}, context=context)
    return cast(JobSearchState, result), history, scorer


@pytest.mark.asyncio
async def test_no_jobs_found_skips_notification_and_succeeds() -> None:
    state, history, scorer = await _invoke(providers=(_Provider("working"),))

    assert state["status"] == "success"
    assert state["selected_job_ids"] == []
    assert "notify" not in state["completed_nodes"]
    assert history.histories[0].run.jobs_received == 0
    assert history.final_runs[0].status is SearchRunStatus.SUCCESS
    assert scorer.calls == []
    json.dumps(state)


@pytest.mark.asyncio
async def test_all_jobs_filtered_skips_scoring_and_notification() -> None:
    state, history, scorer = await _invoke(
        providers=(_Provider("working", jobs=(_raw("blocked", company="Blocked Corp"),)),),
        preferences=SearchPreferences(excluded_companies=("Blocked Corp",)),
    )

    assert state["status"] == "success"
    assert state["candidate_job_ids"] == []
    assert scorer.calls == []
    assert history.histories[0].run.jobs_filtered_out == 1
    assert history.final_runs[0].jobs_selected == 0


@pytest.mark.asyncio
async def test_selected_jobs_are_persisted_before_notification_is_sent() -> None:
    notifications = _Notifications(
        NotificationDispatch(notification_ids=(_NOTIFICATION_ID,), sent_count=1)
    )
    state, history, _ = await _invoke(
        providers=(_Provider("working", jobs=(_raw("selected"),)),),
        scores={"selected": 92},
        notifications=notifications,
    )

    assert state["status"] == "success"
    assert state["notification_status"] == "sent"
    assert state["notification_ids"] == [str(_NOTIFICATION_ID)]
    assert state["completed_nodes"].index("persist") < state["completed_nodes"].index("notify")
    assert notifications.calls == 1
    assert history.final_runs[0].notifications_sent == 1


@pytest.mark.asyncio
async def test_persisted_run_retains_langsmith_root_trace_id() -> None:
    trace_id = UUID(int=106)
    _, history, _ = await _invoke(
        providers=(_Provider("working", jobs=(_raw("traced"),)),),
        scores={"traced": 92},
        run_id=106,
        langsmith_trace_id=trace_id,
    )

    assert history.histories[0].run.langsmith_trace_id == str(trace_id)


@pytest.mark.asyncio
async def test_repeated_job_across_queries_retains_each_discovery_occurrence() -> None:
    second_query_id = UUID(int=6)
    queries = (
        SearchQuery(
            query_id=_QUERY_ID,
            terms="Applied AI Engineer",
            target_title="Applied AI Engineer",
            rationale="Primary title search.",
        ),
        SearchQuery(
            query_id=second_query_id,
            terms="Applied AI Engineer",
            target_title="Applied AI Engineer",
            remote_only=True,
            rationale="Remote title search.",
        ),
    )

    state, history, _ = await _invoke(
        providers=(_Provider("working", jobs=(_raw("repeated"),)),),
        queries=queries,
        scores={"repeated": 92},
        notifications=_Notifications(
            NotificationDispatch(notification_ids=(_NOTIFICATION_ID,), sent_count=1)
        ),
        run_id=107,
    )

    persisted = history.histories[0]
    assert state["status"] == "success"
    assert persisted.run.jobs_received == 2
    assert persisted.run.jobs_normalized == 2
    assert persisted.run.jobs_duplicate == 1
    assert len(persisted.canonical_jobs) == 1
    assert [observation.search_query_id for observation in persisted.observations] == [
        _QUERY_ID,
        second_query_id,
    ]
    assert [observation.duplicate_reason is not None for observation in persisted.observations] == [
        False,
        True,
    ]


@pytest.mark.asyncio
async def test_persistence_failure_reports_safe_stage_and_type(
    caplog: pytest.LogCaptureFixture,
) -> None:
    private_detail = "private database response must not be logged"

    state, history, _ = await _invoke(
        providers=(_Provider("working", jobs=(_raw("selected"),)),),
        history_error=RuntimeError(private_detail),
        run_id=108,
    )

    assert state["status"] == "failed"
    assert state["error_code"] == "history_persistence_failed"
    assert state["error_stage"] == "database"
    assert state["error_type"] == "RuntimeError"
    assert history.histories == []
    matching = [
        record for record in caplog.records if record.message == "history_persistence_failed"
    ]
    assert len(matching) == 1
    assert getattr(matching[0], "failure_stage", None) == "database"
    assert getattr(matching[0], "error_type", None) == "RuntimeError"
    assert private_detail not in caplog.text


@pytest.mark.asyncio
async def test_already_sent_notification_is_an_idempotent_success() -> None:
    notifications = _Notifications(
        NotificationDispatch(
            notification_ids=(_NOTIFICATION_ID,),
            sent_count=0,
            already_sent=True,
        )
    )
    state, history, _ = await _invoke(
        providers=(_Provider("working", jobs=(_raw("selected"),)),),
        scores={"selected": 90},
        notifications=notifications,
        run_id=101,
    )

    assert state["status"] == "success"
    assert state["notification_status"] == "already_sent"
    assert history.final_runs[0].notifications_sent == 0


@pytest.mark.asyncio
async def test_one_provider_failure_yields_partial_success() -> None:
    state, history, _ = await _invoke(
        providers=(
            _Provider("failed", error=ProviderRequestError("unavailable")),
            _Provider("working", jobs=(_raw("low"),)),
        ),
        scores={"low": 60},
        run_id=102,
    )

    assert state["status"] == "partial_success"
    assert any(item.startswith("provider_failed:failed") for item in state["warnings"])
    assert len(history.histories[0].provider_runs) == 2
    assert history.final_runs[0].error_code == "partial_success"


@pytest.mark.asyncio
async def test_all_provider_failures_are_persisted_as_a_failed_run() -> None:
    state, history, _ = await _invoke(
        providers=(
            _Provider("one", error=ProviderRequestError("unavailable")),
            _Provider("two", error=ProviderRequestError("unavailable")),
        ),
        run_id=103,
    )

    assert state["status"] == "failed"
    assert state["error_code"] == "all_providers_failed"
    assert state["persisted"] is True
    assert len(history.histories[0].provider_runs) == 2
    assert history.final_runs[0].status is SearchRunStatus.FAILED


@pytest.mark.asyncio
async def test_partial_llm_scoring_failure_keeps_successful_selection() -> None:
    notifications = _Notifications(
        NotificationDispatch(notification_ids=(_NOTIFICATION_ID,), sent_count=1)
    )
    state, history, scorer = await _invoke(
        providers=(_Provider("working", jobs=(_raw("good"), _raw("bad"))),),
        scores={"good": 90, "bad": 88},
        scoring_failures=frozenset({"bad"}),
        notifications=notifications,
        run_id=104,
    )

    assert state["status"] == "partial_success"
    assert set(scorer.calls) == {"good", "bad"}
    assert len(state["selected_job_ids"]) == 1
    assert history.histories[0].run.jobs_scored == 1
    assert history.final_runs[0].notifications_sent == 1


@pytest.mark.asyncio
async def test_profile_loading_failure_finalizes_without_invalid_persistence() -> None:
    state, history, _ = await _invoke(
        providers=(_Provider("working"),),
        profile_error=RuntimeError("database unavailable"),
        run_id=105,
    )

    assert state["status"] == "failed"
    assert state["error_code"] == "profile_loading_failed"
    assert state["completed_nodes"] == ["load_profile", "finalize"]
    assert history.histories == []
    assert history.final_runs == []
