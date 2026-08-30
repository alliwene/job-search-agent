"""Expected authentication and authorization failures."""

from job_notifier.exceptions import JobNotifierError


class AuthenticationError(JobNotifierError):
    """The request did not contain an acceptable API access token."""


class AuthorizationError(JobNotifierError):
    """A valid principal may not perform the requested action."""


__all__ = ["AuthenticationError", "AuthorizationError"]
