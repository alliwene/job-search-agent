"""Typed application exceptions."""


class JobNotifierError(Exception):
    """Base class for expected application failures."""


class ConfigurationError(JobNotifierError):
    """Raised when application configuration is unusable."""


class EntityNotFoundError(JobNotifierError):
    """Raised when a user-scoped entity does not exist."""


class InvalidPreferenceUpdateError(JobNotifierError):
    """Raised when a partial preference update cannot form a valid document."""


class MonitoringAuthenticationError(JobNotifierError):
    """Raised when the dedicated metrics credential is missing or invalid."""


class MonitoringNotFoundError(JobNotifierError):
    """Raised when the metrics surface is disabled or unavailable."""


class ReadinessUnavailableError(JobNotifierError):
    """Raised when process dependencies are not ready to serve traffic."""

    def __init__(self, *, database: bool, migrations: bool) -> None:
        super().__init__("service is not ready")
        self.database = database
        self.migrations = migrations


class ResumeFilenameRequiredError(JobNotifierError):
    """Raised when an uploaded resume has no source filename."""


class ResumeTooLargeError(JobNotifierError):
    """Raised when an uploaded resume exceeds the configured byte limit."""


class PersistenceError(JobNotifierError):
    """Raised when a persistence boundary cannot complete an operation."""


class ScheduleClaimLostError(JobNotifierError):
    """Raised when a worker no longer owns the schedule occurrence it completed."""
