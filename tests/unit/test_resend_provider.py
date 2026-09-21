"""Contract tests for the bounded Resend HTTP adapter."""

from typing import Any
from uuid import UUID

import httpx
import pytest

from job_notifier.domain.enums import NotificationStatus
from job_notifier.domain.notifications import Notification
from job_notifier.notifications.resend import ResendEmailProvider


def _notification() -> Notification:
    return Notification(
        id=UUID(int=1),
        user_id=UUID(int=2),
        search_run_id=UUID(int=3),
        channel="email",
        destination="alli@example.com",
        subject="Two new roles",
        body="<p>Safe digest</p>",
        idempotency_key="email-digest-v1:user:run",
        status=NotificationStatus.SENDING,
    )


def _provider(client: httpx.AsyncClient, *, retry_attempts: int = 3) -> ResendEmailProvider:
    return ResendEmailProvider(
        client=client,
        api_key="resend-secret",
        sender="Job Notifier <jobs@notify.example.com>",
        base_url="https://api.resend.test",
        retry_attempts=retry_attempts,
        retry_backoff_seconds=0,
    )


@pytest.mark.asyncio
async def test_resend_provider_sends_html_with_stable_idempotency_key() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["request"] = request
        return httpx.Response(200, json={"id": "message-123"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await _provider(client).send(_notification())

    request = captured["request"]
    assert isinstance(request, httpx.Request)
    assert request.url == "https://api.resend.test/emails"
    assert request.headers["authorization"] == "Bearer resend-secret"
    assert request.headers["idempotency-key"] == "email-digest-v1:user:run"
    assert request.read() == (
        b'{"from":"Job Notifier <jobs@notify.example.com>",'
        b'"to":["alli@example.com"],"subject":"Two new roles",'
        b'"html":"<p>Safe digest</p>"}'
    )
    assert result.status is NotificationStatus.SENT
    assert result.provider_message_id == "message-123"


@pytest.mark.asyncio
async def test_resend_provider_retries_transient_failures_with_the_same_key() -> None:
    keys: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        keys.append(request.headers["idempotency-key"])
        if len(keys) == 1:
            return httpx.Response(503, json={"message": "temporarily unavailable"})
        return httpx.Response(200, json={"id": "message-after-retry"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await _provider(client).send(_notification())

    assert keys == ["email-digest-v1:user:run", "email-digest-v1:user:run"]
    assert result.status is NotificationStatus.SENT
    assert result.provider_message_id == "message-after-retry"


@pytest.mark.asyncio
async def test_resend_provider_does_not_retry_a_rejected_request() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(422, json={"message": "invalid sender"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await _provider(client).send(_notification())

    assert calls == 1
    assert result.status is NotificationStatus.FAILED
    assert result.error_code == "resend_rejected"
    assert "invalid sender" not in (result.error_message or "")
