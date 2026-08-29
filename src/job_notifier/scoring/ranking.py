"""Pure deterministic ranking and bounded selection."""

from collections.abc import Sequence

from job_notifier.scoring.models import ScoredJob


def rank_scored_jobs(jobs: Sequence[ScoredJob]) -> tuple[ScoredJob, ...]:
    """Rank by score, recency, and stable canonical identity."""
    return tuple(sorted(jobs, key=_ranking_key))


def select_ranked_jobs(
    jobs: Sequence[ScoredJob],
    *,
    minimum_score: int,
    limit: int,
) -> tuple[ScoredJob, ...]:
    """Keep ranked jobs meeting the user threshold within the notification bound."""
    if not 0 <= minimum_score <= 100:
        raise ValueError("minimum_score must be between 0 and 100")
    if limit < 1:
        raise ValueError("selection limit must be positive")
    return tuple(job for job in jobs if job.score.total_score >= minimum_score)[:limit]


def _ranking_key(item: ScoredJob) -> tuple[int, float, str, str]:
    recency = item.job.posted_at or item.job.discovered_at
    return (
        -item.score.total_score,
        -recency.timestamp(),
        item.job.canonical_key,
        str(item.job.id),
    )
