"""Typed application exceptions."""


class JobNotifierError(Exception):
    """Base class for expected application failures."""


class ConfigurationError(JobNotifierError):
    """Raised when application configuration is unusable."""


class EntityNotFoundError(JobNotifierError):
    """Raised when a user-scoped entity does not exist."""


class PersistenceError(JobNotifierError):
    """Raised when a persistence boundary cannot complete an operation."""
