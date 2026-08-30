"""Typed notification failures surfaced to graph failure isolation."""

from job_notifier.exceptions import JobNotifierError


class NotificationError(JobNotifierError):
    """Base class for expected notification failures."""


class NotificationDestinationError(NotificationError):
    """Raised when a run has no configured delivery destination."""


class NotificationDeliveryError(NotificationError):
    """Raised after a provider failure has been persisted."""
