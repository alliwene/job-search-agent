"""Expected failures at personalization boundaries."""

from job_notifier.exceptions import JobNotifierError


class PersonalizationError(JobNotifierError):
    """Base class for profile-source processing failures."""


class ResumeParseError(PersonalizationError):
    """Raised when an uploaded resume cannot be safely converted to text."""


class WebsiteFetchError(PersonalizationError):
    """Raised when a website cannot be safely fetched or parsed."""


class ProfileExtractionError(PersonalizationError):
    """Raised when structured profile extraction does not produce valid facts."""


class ProfileMergeError(PersonalizationError):
    """Raised when active sources cannot form a candidate profile."""
