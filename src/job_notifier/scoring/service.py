"""Filter-first, bounded-concurrency job scoring and deterministic selection."""

import asyncio
from collections.abc import Sequence
from typing import Protocol

from job_notifier.domain.jobs import (
    JobPosting,
    SearchPreferences,
)
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.domain.scoring import JobMatchScore
from job_notifier.observability.decorators import trace_boundary
from job_notifier.observability.privacy import (
    safe_scoring_task_inputs,
    safe_scoring_task_output,
)
from job_notifier.scoring.exceptions import JobScoringError
from job_notifier.scoring.filtering import HardFilter
from job_notifier.scoring.models import (
    FilterDecision,
    RankedSelectionResult,
    ScoredJob,
    ScoringBatchResult,
    ScoringFailure,
    ScoringPolicy,
    ScoringRunResult,
)
from job_notifier.scoring.ranking import rank_scored_jobs, select_ranked_jobs


class JobScorer(Protocol):
    @property
    def scorer_version(self) -> str: ...

    @property
    def model_name(self) -> str: ...

    async def score(
        self,
        *,
        profile: CandidateProfile,
        preferences: SearchPreferences,
        job: JobPosting,
        policy: ScoringPolicy,
    ) -> JobMatchScore: ...


class JobScoringService:
    """Coordinate deterministic eligibility, semantic scoring, ranking, and selection."""

    def __init__(
        self,
        *,
        scorer: JobScorer,
        policy: ScoringPolicy,
        hard_filter: HardFilter | None = None,
    ) -> None:
        self._scorer = scorer
        self._policy = policy
        self._hard_filter = hard_filter or HardFilter()

    async def evaluate(
        self,
        *,
        jobs: Sequence[JobPosting],
        profile: CandidateProfile,
        preferences: SearchPreferences,
    ) -> ScoringRunResult:
        """Evaluate one run while isolating individual LLM failures."""
        filter_decisions = self.hard_filter(jobs=jobs, preferences=preferences)
        scoring_result = await self.score_jobs(
            filter_decisions=filter_decisions,
            profile=profile,
            preferences=preferences,
        )
        selection = self.rank_and_select(
            scored_jobs=scoring_result.scored_jobs,
            preferences=preferences,
        )
        return ScoringRunResult(
            filter_decisions=filter_decisions,
            scored_jobs=scoring_result.scored_jobs,
            scoring_failures=scoring_result.failures,
            ranked_jobs=selection.ranked_jobs,
            selected_jobs=selection.selected_jobs,
        )

    def hard_filter(
        self,
        *,
        jobs: Sequence[JobPosting],
        preferences: SearchPreferences,
    ) -> tuple[FilterDecision, ...]:
        """Apply deterministic eligibility policy to every current canonical job."""
        return tuple(
            FilterDecision(job=job, result=self._hard_filter.evaluate(job, preferences))
            for job in jobs
        )

    async def score_jobs(
        self,
        *,
        filter_decisions: Sequence[FilterDecision],
        profile: CandidateProfile,
        preferences: SearchPreferences,
    ) -> ScoringBatchResult:
        """Score only eligible jobs with bounded, failure-isolated concurrency."""
        eligible_jobs = tuple(
            decision.job for decision in filter_decisions if decision.result.accepted
        )
        max_jobs = min(
            self._policy.max_jobs_to_score,
            preferences.max_jobs_to_score_per_run,
        )
        scoring_candidates = tuple(sorted(eligible_jobs, key=_candidate_key))[:max_jobs]
        semaphore = asyncio.Semaphore(self._policy.max_concurrency)
        outcomes = await asyncio.gather(
            *(
                self._score_one(
                    job=job,
                    profile=profile,
                    preferences=preferences,
                    semaphore=semaphore,
                )
                for job in scoring_candidates
            )
        )
        scored_jobs = tuple(outcome for outcome in outcomes if isinstance(outcome, ScoredJob))
        failures = tuple(outcome for outcome in outcomes if isinstance(outcome, ScoringFailure))
        return ScoringBatchResult(scored_jobs=scored_jobs, failures=failures)

    def rank_and_select(
        self,
        *,
        scored_jobs: Sequence[ScoredJob],
        preferences: SearchPreferences,
    ) -> RankedSelectionResult:
        """Rank successful scores and select a bounded leading score prefix."""
        ranked_jobs = rank_scored_jobs(scored_jobs)
        selected_jobs = select_ranked_jobs(
            ranked_jobs,
            minimum_score=preferences.minimum_match_score,
            limit=self._policy.max_selected_jobs,
        )
        return RankedSelectionResult(
            ranked_jobs=ranked_jobs,
            selected_jobs=selected_jobs,
        )

    @trace_boundary(
        name="score_job",
        run_type="chain",
        process_inputs=safe_scoring_task_inputs,
        process_outputs=safe_scoring_task_output,
    )
    async def _score_one(
        self,
        *,
        job: JobPosting,
        profile: CandidateProfile,
        preferences: SearchPreferences,
        semaphore: asyncio.Semaphore,
    ) -> ScoredJob | ScoringFailure:
        async with semaphore:
            try:
                async with asyncio.timeout(self._policy.job_timeout_seconds):
                    score = await self._scorer.score(
                        profile=profile,
                        preferences=preferences,
                        job=job,
                        policy=self._policy,
                    )
                self._policy.validate_score(score)
                return ScoredJob(job=job, score=score)
            except TimeoutError:
                return ScoringFailure(job_id=job.id, error_code="scoring_timeout")
            except JobScoringError:
                return ScoringFailure(job_id=job.id, error_code="job_scoring_error")
            except Exception:
                return ScoringFailure(job_id=job.id, error_code="unexpected_scoring_error")


def _candidate_key(job: JobPosting) -> tuple[float, str, str]:
    recency = job.posted_at or job.discovered_at
    return (-recency.timestamp(), job.canonical_key, str(job.id))
