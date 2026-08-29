"""Deterministic filtering and structured semantic job scoring."""

from job_notifier.scoring.factory import create_job_scoring_service, create_scoring_policy
from job_notifier.scoring.filtering import FilterReason, HardFilter
from job_notifier.scoring.models import (
    FilterDecision,
    ScoredJob,
    ScoringFailure,
    ScoringPolicy,
    ScoringRunResult,
    ScoringWeights,
    StructuredJobScore,
)
from job_notifier.scoring.ranking import rank_scored_jobs, select_ranked_jobs
from job_notifier.scoring.scorer import JobScorer, OpenAIJobScorer
from job_notifier.scoring.service import JobScoringService

__all__ = [
    "FilterDecision",
    "FilterReason",
    "HardFilter",
    "JobScorer",
    "JobScoringService",
    "OpenAIJobScorer",
    "ScoredJob",
    "ScoringFailure",
    "ScoringPolicy",
    "ScoringRunResult",
    "ScoringWeights",
    "StructuredJobScore",
    "create_job_scoring_service",
    "create_scoring_policy",
    "rank_scored_jobs",
    "select_ranked_jobs",
]
