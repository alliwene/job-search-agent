"""Tests for bounded scoring orchestration and deterministic ranking."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from job_notifier.domain.enums import JobRecommendation, WorkArrangement
from job_notifier.domain.jobs import (
    JobPosting,
    SearchPreferences,
)
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.domain.scoring import JobMatchScore
from job_notifier.scoring.exceptions import JobScoringError
from job_notifier.scoring.filtering import HardFilter
from job_notifier.scoring.models import ScoredJob, ScoringPolicy
from job_notifier.scoring.ranking import rank_scored_jobs, select_ranked_jobs
from job_notifier.scoring.service import JobScoringService

_NOW = datetime(2026, 8, 29, 9, 0, tzinfo=UTC)
_COMPONENT_MAXIMA = (30, 20, 15, 10, 10, 5, 5, 5)


class _FakeScorer:
    def __init__(
        self,
        scores: dict[str, int],
        *,
        failures: frozenset[str] = frozenset(),
        delay: float = 0.01,
    ) -> None:
        self._scores = scores
        self._failures = failures
        self._delay = delay
        self.active = 0
        self.max_active = 0
        self.called: list[str] = []

    @property
    def scorer_version(self) -> str:
        return "fake-v1"

    @property
    def model_name(self) -> str:
        return "fake-model"

    async def score(
        self,
        *,
        profile: object,
        preferences: object,
        job: JobPosting,
        policy: object,
    ) -> JobMatchScore:
        del profile, preferences, policy
        self.called.append(job.canonical_key)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(self._delay)
            if job.canonical_key in self._failures:
                raise JobScoringError("fake failure")
            return _score(self._scores[job.canonical_key])
        finally:
            self.active -= 1


def _profile() -> CandidateProfile:
    return CandidateProfile(
        profile_id=UUID(int=100),
        user_id=UUID(int=101),
        version=1,
        skills=("Python",),
    )


def _job(
    number: int,
    *,
    age_days: int,
    company: str = "Example Corp",
    remote_type: WorkArrangement = WorkArrangement.REMOTE,
) -> JobPosting:
    return JobPosting(
        id=UUID(int=number),
        source="example",
        company_name=company,
        title="Platform Engineer",
        location="Remote",
        remote_type=remote_type,
        description="Build Python services.",
        posted_at=_NOW - timedelta(days=age_days),
        discovered_at=_NOW,
        canonical_url=f"https://jobs.example.test/{number}",
        content_hash=f"{number:x}".rjust(64, "0"),
        canonical_key=f"job-{number}",
    )


def _score(total: int) -> JobMatchScore:
    remaining = total
    components: list[int] = []
    for maximum in _COMPONENT_MAXIMA:
        component = min(remaining, maximum)
        components.append(component)
        remaining -= component
    assert remaining == 0
    if total >= 90:
        recommendation = JobRecommendation.STRONG_APPLY
    elif total >= 80:
        recommendation = JobRecommendation.APPLY
    elif total >= 70:
        recommendation = JobRecommendation.CONSIDER
    else:
        recommendation = JobRecommendation.SKIP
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


@pytest.mark.asyncio
async def test_service_filters_first_and_enforces_scoring_bounds() -> None:
    jobs = (
        _job(1, age_days=3),
        _job(2, age_days=1),
        _job(3, age_days=2),
        _job(4, age_days=0),
        _job(5, age_days=0, company="Blocked Corp"),
    )
    scorer = _FakeScorer({"job-1": 80, "job-2": 90, "job-3": 85, "job-4": 95})
    service = JobScoringService(
        scorer=scorer,
        hard_filter=HardFilter(clock=lambda: _NOW),
        policy=ScoringPolicy(
            version="scoring-v1",
            max_concurrency=2,
            max_jobs_to_score=3,
            max_selected_jobs=2,
        ),
    )

    result = await service.evaluate(
        jobs=jobs,
        profile=_profile(),
        preferences=SearchPreferences(
            excluded_companies=("Blocked Corp",),
            minimum_match_score=80,
        ),
    )

    assert len(result.filter_decisions) == 5
    assert result.filter_decisions[-1].result.accepted is False
    assert set(scorer.called) == {"job-2", "job-3", "job-4"}
    assert scorer.max_active == 2
    assert tuple(item.job.canonical_key for item in result.ranked_jobs) == (
        "job-4",
        "job-2",
        "job-3",
    )
    assert tuple(item.job.canonical_key for item in result.selected_jobs) == (
        "job-4",
        "job-2",
    )


@pytest.mark.asyncio
async def test_service_isolates_one_job_scoring_failure() -> None:
    scorer = _FakeScorer(
        {"job-1": 82, "job-2": 88},
        failures=frozenset({"job-2"}),
        delay=0,
    )
    service = JobScoringService(
        scorer=scorer,
        hard_filter=HardFilter(clock=lambda: _NOW),
        policy=ScoringPolicy(version="scoring-v1"),
    )

    result = await service.evaluate(
        jobs=(_job(1, age_days=1), _job(2, age_days=1)),
        profile=_profile(),
        preferences=SearchPreferences(minimum_match_score=80),
    )

    assert tuple(item.job.canonical_key for item in result.scored_jobs) == ("job-1",)
    assert result.scoring_failures[0].error_code == "job_scoring_error"
    assert result.partial_success is True


def test_ranking_breaks_score_ties_by_recency_then_identity() -> None:
    same_score = _score(85)
    older = ScoredJob(job=_job(1, age_days=3), score=same_score)
    newer_b = ScoredJob(job=_job(3, age_days=1), score=same_score)
    newer_a = ScoredJob(job=_job(2, age_days=1), score=same_score)

    ranked = rank_scored_jobs((older, newer_b, newer_a))
    selected = select_ranked_jobs(ranked, minimum_score=85, limit=2)

    assert tuple(item.job.canonical_key for item in ranked) == ("job-2", "job-3", "job-1")
    assert selected == ranked[:2]


def test_selection_removes_scores_below_user_threshold() -> None:
    ranked = rank_scored_jobs(
        (
            ScoredJob(job=_job(1, age_days=1), score=_score(79)),
            ScoredJob(job=_job(2, age_days=1), score=_score(80)),
        )
    )

    selected = select_ranked_jobs(ranked, minimum_score=80, limit=10)

    assert tuple(item.score.total_score for item in selected) == (80,)
