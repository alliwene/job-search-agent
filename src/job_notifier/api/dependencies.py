"""FastAPI authentication and permission dependencies."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from job_notifier.api.runtime import ApiRuntime
from job_notifier.auth.exceptions import AuthenticationError, AuthorizationError
from job_notifier.auth.models import AuthenticatedPrincipal, PrincipalType

_bearer = HTTPBearer(auto_error=False)


def get_runtime(request: Request) -> ApiRuntime:
    """Return the process runtime attached by the app factory."""
    runtime = getattr(request.app.state, "runtime", None)
    if not isinstance(runtime, ApiRuntime):
        raise RuntimeError("API runtime is not initialized")
    return runtime


async def authenticated_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    runtime: Annotated[ApiRuntime, Depends(get_runtime)],
) -> AuthenticatedPrincipal:
    """Validate a bearer token and resolve a human identity to an internal owner."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Bearer access token is required")
    unresolved = await runtime.verifier.verify(credentials.credentials)
    return await runtime.identities.resolve(unresolved)


async def current_user(
    principal: Annotated[AuthenticatedPrincipal, Depends(authenticated_principal)],
) -> AuthenticatedPrincipal:
    """Require an active, internally resolved human principal."""
    if principal.principal_type is not PrincipalType.USER or principal.user_id is None:
        raise AuthorizationError("a human user principal is required")
    return principal


def require_user_permission(
    permission: str,
) -> Callable[..., object]:
    """Build a dependency enforcing human type, action permission, and local identity."""

    async def dependency(
        principal: Annotated[AuthenticatedPrincipal, Depends(current_user)],
    ) -> AuthenticatedPrincipal:
        if permission not in principal.permissions:
            raise AuthorizationError(f"missing required permission: {permission}")
        return principal

    return dependency


def require_service_permission(
    permission: str,
) -> Callable[..., object]:
    """Build a dependency restricted to machine-to-machine service principals."""

    async def dependency(
        principal: Annotated[AuthenticatedPrincipal, Depends(authenticated_principal)],
    ) -> AuthenticatedPrincipal:
        if principal.principal_type is not PrincipalType.SERVICE:
            raise AuthorizationError("a service principal is required")
        if permission not in principal.permissions:
            raise AuthorizationError(f"missing required permission: {permission}")
        return principal

    return dependency


__all__ = [
    "authenticated_principal",
    "current_user",
    "get_runtime",
    "require_service_permission",
    "require_user_permission",
]
