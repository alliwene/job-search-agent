"""Auth0-compatible JWT verification with bounded JWKS caching."""

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from time import monotonic
from typing import Protocol, cast

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from jwt.algorithms import RSAAlgorithm
from jwt.exceptions import InvalidTokenError

from job_notifier.auth.exceptions import AuthenticationError
from job_notifier.auth.models import AuthenticatedPrincipal, PrincipalType
from job_notifier.config import AuthSettings

MonotonicClock = Callable[[], float]


class AccessTokenVerifier(Protocol):
    """Provider-neutral access-token verification seam."""

    async def verify(self, token: str) -> AuthenticatedPrincipal:
        """Validate a raw token and return only application-safe principal data."""
        ...


@dataclass(frozen=True, slots=True)
class _CachedKey:
    key: RSAPublicKey
    expires_at: float


class JwksKeyResolver:
    """Resolve RSA signing keys with a bounded TTL cache and rotation refresh."""

    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        jwks_url: str,
        algorithm: str,
        ttl_seconds: float,
        max_keys: int,
        max_response_bytes: int = 1_000_000,
        clock: MonotonicClock = monotonic,
    ) -> None:
        self._client = client
        self._jwks_url = jwks_url
        self._algorithm = algorithm
        self._ttl_seconds = ttl_seconds
        self._max_keys = max_keys
        self._max_response_bytes = max_response_bytes
        self._clock = clock
        self._keys: dict[str, _CachedKey] = {}
        self._lock = asyncio.Lock()

    async def resolve(self, key_id: str) -> RSAPublicKey:
        """Return a current key, refreshing once when a rotated key id appears."""
        now = self._clock()
        cached = self._keys.get(key_id)
        if cached is not None and cached.expires_at > now:
            return cached.key
        async with self._lock:
            now = self._clock()
            cached = self._keys.get(key_id)
            if cached is not None and cached.expires_at > now:
                return cached.key
            await self._refresh(now=now)
            resolved = self._keys.get(key_id)
            if resolved is None:
                raise AuthenticationError("access token signing key is unknown")
            return resolved.key

    async def _refresh(self, *, now: float) -> None:
        try:
            response = await self._client.get(self._jwks_url)
            response.raise_for_status()
            if len(response.content) > self._max_response_bytes:
                raise AuthenticationError("access token signing keys are invalid")
            document = response.json()
        except AuthenticationError:
            raise
        except (httpx.HTTPError, ValueError) as error:
            raise AuthenticationError("access token signing keys are unavailable") from error
        if not isinstance(document, Mapping):
            raise AuthenticationError("access token signing keys are invalid")
        raw_keys = document.get("keys")
        if not isinstance(raw_keys, list) or not raw_keys or len(raw_keys) > self._max_keys:
            raise AuthenticationError("access token signing keys are invalid")

        refreshed: dict[str, _CachedKey] = {}
        for raw_key in raw_keys:
            if not isinstance(raw_key, Mapping):
                raise AuthenticationError("access token signing keys are invalid")
            key_id = raw_key.get("kid")
            if (
                not isinstance(key_id, str)
                or not key_id
                or key_id in refreshed
                or raw_key.get("kty") != "RSA"
                or raw_key.get("use", "sig") != "sig"
                or raw_key.get("alg", self._algorithm) != self._algorithm
            ):
                raise AuthenticationError("access token signing keys are invalid")
            try:
                parsed_key = RSAAlgorithm.from_jwk(dict(raw_key))
            except (KeyError, TypeError, ValueError) as error:
                raise AuthenticationError("access token signing keys are invalid") from error
            refreshed[key_id] = _CachedKey(
                key=cast(RSAPublicKey, parsed_key),
                expires_at=now + self._ttl_seconds,
            )
        self._keys = refreshed


class Auth0AccessTokenVerifier:
    """Verify Auth0 API access tokens without leaking provider claims downstream."""

    def __init__(self, *, settings: AuthSettings, keys: JwksKeyResolver) -> None:
        if not settings.required:
            raise ValueError("Auth0 verifier requires AUTH_REQUIRED=true")
        self._settings = settings
        self._keys = keys

    async def verify(self, token: str) -> AuthenticatedPrincipal:
        """Verify signature and registered claims using the configured API policy."""
        if not token or len(token) > 16_384:
            raise AuthenticationError("access token is malformed")
        try:
            header = jwt.get_unverified_header(token)
        except InvalidTokenError as error:
            raise AuthenticationError("access token is malformed") from error
        if header.get("alg") != self._settings.algorithm:
            raise AuthenticationError("access token signing algorithm is not allowed")
        key_id = header.get("kid")
        if not isinstance(key_id, str) or not key_id or len(key_id) > 512:
            raise AuthenticationError("access token has no signing key id")
        key = await self._keys.resolve(key_id)
        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=[self._settings.algorithm],
                audience=self._settings.audience,
                issuer=self._settings.issuer,
                leeway=self._settings.clock_skew_seconds,
                options={"require": ["aud", "exp", "iss", "sub"]},
            )
        except InvalidTokenError as error:
            raise AuthenticationError("access token is invalid") from error

        token_use = claims.get("token_use")
        if token_use is not None and token_use != "access":
            raise AuthenticationError("ID tokens are not accepted for API authorization")
        if "nonce" in claims:
            raise AuthenticationError("ID tokens are not accepted for API authorization")
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise AuthenticationError("access token subject is invalid")
        permissions = _permissions(claims)
        grant_type = claims.get("gty")
        principal_type = (
            PrincipalType.SERVICE if grant_type == "client-credentials" else PrincipalType.USER
        )
        return AuthenticatedPrincipal(
            issuer=self._settings.issuer,
            subject=subject,
            permissions=permissions,
            principal_type=principal_type,
        )


class DisabledAccessTokenVerifier:
    """Fail closed when the management API was started without authentication."""

    async def verify(self, token: str) -> AuthenticatedPrincipal:
        """Refuse every management request regardless of supplied credentials."""
        del token
        raise AuthenticationError("management API authentication is not configured")


def _permissions(claims: Mapping[str, object]) -> frozenset[str]:
    raw_permissions = claims.get("permissions", [])
    if not isinstance(raw_permissions, list) or not all(
        isinstance(value, str) and value for value in raw_permissions
    ):
        raise AuthenticationError("access token permissions claim is invalid")
    raw_scope = claims.get("scope", "")
    if not isinstance(raw_scope, str):
        raise AuthenticationError("access token scope claim is invalid")
    return frozenset((*raw_permissions, *raw_scope.split()))


__all__ = [
    "AccessTokenVerifier",
    "Auth0AccessTokenVerifier",
    "DisabledAccessTokenVerifier",
    "JwksKeyResolver",
]
