"""Composition root for the Phase 4 job-scoring service."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from job_notifier.config import Settings
from job_notifier.constants import SCORING_POLICY_VERSION
from job_notifier.llm.factory import create_openai_client
from job_notifier.scoring.models import ScoringPolicy, ScoringWeights
from job_notifier.scoring.scorer import OpenAIJobScorer
from job_notifier.scoring.service import JobScoringService


def create_scoring_policy(settings: Settings) -> ScoringPolicy:
    """Snapshot validated application settings into a versioned scoring policy."""
    scoring = settings.scoring
    return ScoringPolicy(
        version=SCORING_POLICY_VERSION,
        weights=ScoringWeights(
            skills=scoring.skills_weight,
            experience=scoring.experience_weight,
            title=scoring.title_weight,
            seniority=scoring.seniority_weight,
            industry=scoring.industry_weight,
            location=scoring.location_weight,
            compensation=scoring.compensation_weight,
            trajectory=scoring.trajectory_weight,
        ),
        max_concurrency=settings.llm.max_concurrency,
        max_jobs_to_score=settings.search.max_jobs_to_score,
        max_selected_jobs=scoring.max_selected_jobs,
        job_timeout_seconds=settings.llm.timeout_seconds,
    )


@asynccontextmanager
async def create_job_scoring_service(
    *,
    settings: Settings,
) -> AsyncIterator[JobScoringService]:
    """Own the OpenAI client and yield the provider-neutral scoring service."""
    openai_client = create_openai_client(settings.llm)
    try:
        yield JobScoringService(
            scorer=OpenAIJobScorer(
                client=openai_client,
                model_name=settings.llm.scoring_model,
                temperature=settings.llm.temperature,
                max_output_tokens=settings.scoring.max_output_tokens,
            ),
            policy=create_scoring_policy(settings),
        )
    finally:
        await openai_client.close()
