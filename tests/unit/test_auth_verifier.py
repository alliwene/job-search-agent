"""Deterministic local-key tests for Auth0-compatible access-token verification."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from jwt.algorithms import RSAAlgorithm

from job_notifier.auth.exceptions import AuthenticationError
from job_notifier.auth.verifier import Auth0AccessTokenVerifier, JwksKeyResolver
from job_notifier.config import AuthSettings
from job_notifier.domain.users import PrincipalType

_ISSUER = "https://tenant.example.test/"
_AUDIENCE = "https://api.job-notifier.example"
_JWKS_URL = f"{_ISSUER}.well-known/jwks.json"
_KEY_PATH = Path(__file__).parents[1] / "fixtures" / "auth_test_private_key.pem"


def _private_key() -> RSAPrivateKey:
    key = serialization.load_pem_private_key(_KEY_PATH.read_bytes(), password=None)
    assert isinstance(key, RSAPrivateKey)
    return key


def _jwk(*, key_id: str) -> dict[str, object]:
    document = RSAAlgorithm.to_jwk(_private_key().public_key(), as_dict=True)
    document.update({"kid": key_id, "alg": "RS256", "use": "sig"})
    return dict(document)


def _token(
    *,
    key_id: str = "key-1",
    subject: str = "auth0|user-1",
    issuer: str = _ISSUER,
    audience: str = _AUDIENCE,
    permissions: tuple[str, ...] = ("profile:read",),
    expires_delta: timedelta = timedelta(minutes=5),
    extra_claims: dict[str, object] | None = None,
) -> str:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "iss": issuer,
        "sub": subject,
        "aud": audience,
        "iat": now,
        "exp": now + expires_delta,
        "permissions": list(permissions),
    }
    claims.update(extra_claims or {})
    return jwt.encode(claims, _private_key(), algorithm="RS256", headers={"kid": key_id})


def _verifier(
    handler: httpx.MockTransport,
) -> tuple[Auth0AccessTokenVerifier, httpx.AsyncClient]:
    settings = AuthSettings(
        _env_file=None,
        required=True,
        issuer=_ISSUER,
        audience=_AUDIENCE,
        jwks_url=_JWKS_URL,
    )
    client = httpx.AsyncClient(transport=handler)
    resolver = JwksKeyResolver(
        client=client,
        jwks_url=_JWKS_URL,
        algorithm="RS256",
        ttl_seconds=300,
        max_keys=5,
    )
    return Auth0AccessTokenVerifier(settings=settings, keys=resolver), client


@pytest.mark.asyncio
async def test_valid_user_and_service_tokens_verify_with_cached_jwks() -> None:
    requests = 0

    def serve_jwks(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        assert str(request.url) == _JWKS_URL
        return httpx.Response(200, json={"keys": [_jwk(key_id="key-1")]})

    verifier, client = _verifier(httpx.MockTransport(serve_jwks))
    try:
        user = await verifier.verify(_token(permissions=("profile:read", "profile:write")))
        service = await verifier.verify(
            _token(
                subject="client-id@clients",
                permissions=("runs:dispatch",),
                extra_claims={"gty": "client-credentials"},
            )
        )
    finally:
        await client.aclose()

    assert user.principal_type is PrincipalType.USER
    assert user.permissions == frozenset({"profile:read", "profile:write"})
    assert user.user_id is None
    assert service.principal_type is PrincipalType.SERVICE
    assert service.permissions == frozenset({"runs:dispatch"})
    assert requests == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "token",
    [
        _token(issuer="https://wrong.example.test/"),
        _token(audience="https://wrong-audience.example.test"),
        _token(expires_delta=timedelta(minutes=-5)),
        _token(extra_claims={"token_use": "id"}),
        _token(extra_claims={"nonce": "id-token-marker"}),
        _token(extra_claims={"nbf": datetime.now(UTC) + timedelta(minutes=5)}),
    ],
    ids=[
        "wrong-issuer",
        "wrong-audience",
        "expired",
        "id-token-use",
        "id-token-nonce",
        "not-yet-valid",
    ],
)
async def test_invalid_registered_claims_and_id_tokens_are_rejected(token: str) -> None:
    verifier, client = _verifier(
        httpx.MockTransport(
            lambda request: httpx.Response(200, json={"keys": [_jwk(key_id="key-1")]})
        )
    )
    try:
        with pytest.raises(AuthenticationError):
            await verifier.verify(token)
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_disallowed_algorithm_is_rejected_before_jwks_fetch() -> None:
    requests = 0

    def serve_jwks(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(200, json={"keys": [_jwk(key_id="key-1")]})

    verifier, client = _verifier(httpx.MockTransport(serve_jwks))
    now = datetime.now(UTC)
    token = jwt.encode(
        {"iss": _ISSUER, "sub": "user", "aud": _AUDIENCE, "exp": now + timedelta(minutes=5)},
        b"local-test-secret-at-least-32-bytes",
        algorithm="HS256",
        headers={"kid": "key-1"},
    )
    try:
        with pytest.raises(AuthenticationError, match="algorithm"):
            await verifier.verify(token)
    finally:
        await client.aclose()
    assert requests == 0


@pytest.mark.asyncio
async def test_unknown_key_id_triggers_one_rotation_refresh() -> None:
    requests = 0

    def serve_jwks(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        key_id = "key-1" if requests == 1 else "key-2"
        return httpx.Response(200, json={"keys": [_jwk(key_id=key_id)]})

    verifier, client = _verifier(httpx.MockTransport(serve_jwks))
    try:
        await verifier.verify(_token(key_id="key-1"))
        rotated = await verifier.verify(_token(key_id="key-2"))
    finally:
        await client.aclose()
    assert rotated.subject == "auth0|user-1"
    assert requests == 2


@pytest.mark.asyncio
async def test_oversized_jwks_document_fails_closed() -> None:
    settings = AuthSettings(
        _env_file=None,
        required=True,
        issuer=_ISSUER,
        audience=_AUDIENCE,
        jwks_url=_JWKS_URL,
    )
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"keys": [_jwk(key_id="key-1")]})
        )
    )
    verifier = Auth0AccessTokenVerifier(
        settings=settings,
        keys=JwksKeyResolver(
            client=client,
            jwks_url=_JWKS_URL,
            algorithm="RS256",
            ttl_seconds=300,
            max_keys=5,
            max_response_bytes=10,
        ),
    )
    try:
        with pytest.raises(AuthenticationError):
            await verifier.verify(_token())
    finally:
        await client.aclose()
