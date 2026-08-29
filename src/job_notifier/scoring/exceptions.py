"""Expected failures at deterministic filtering and semantic-scoring boundaries."""

from job_notifier.exceptions import JobNotifierError


class ScoringError(JobNotifierError):
    """Base class for Phase 4 filtering and scoring failures."""


class ScoringConfigurationError(ScoringError):
    """Raised when a scoring policy cannot be applied safely."""


class JobScoringError(ScoringError):
    """Raised when one job cannot produce a validated structured score."""
