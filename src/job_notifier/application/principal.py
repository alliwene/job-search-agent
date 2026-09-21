"""Resolved-principal invariants shared by owner-scoped use cases."""

from uuid import UUID

from job_notifier.domain.users import AuthenticatedPrincipal


def user_id(principal: AuthenticatedPrincipal) -> UUID:
    """Return the internal owner id guaranteed by the HTTP authorization dependency."""
    if principal.user_id is None:
        raise RuntimeError("resolved user principal is missing its internal user id")
    return principal.user_id
