"""Candidate-profile ingestion, extraction, merging, and versioning."""

from job_notifier.personalization.factory import create_personalization_service
from job_notifier.personalization.models import (
    PersonalizationRequest,
    PersonalizationResult,
    ResumeUpload,
)
from job_notifier.personalization.service import PersonalizationService

__all__ = [
    "PersonalizationRequest",
    "PersonalizationResult",
    "PersonalizationService",
    "ResumeUpload",
    "create_personalization_service",
]
