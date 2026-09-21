"""Bounded, idempotency-aware Resend email adapter."""

import asyncio
import json
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from job_notifier.domain.enums import NotificationStatus
from job_notifier.domain.notifications import (
    Notification,
    NotificationResult,
)


class _ResendResponse(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    id: str = Field(min_length=1, max_length=500)


@dataclass(frozen=True, slots=True)
class _AttemptOutcome:
    result: NotificationResult
    retryable: bool


class ResendEmailProvider:
    """Send one persisted HTML email intent through the Resend HTTP API."""

    def __init__(
        self,
        *,
        api_key: str,
        sender: str,
        base_url: str = "https://api.resend.com",
        timeout_seconds: float = 10.0,
        max_response_bytes: int = 1_000_000,
        retry_attempts: int = 3,
        retry_backoff_seconds: float = 0.5,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key.strip() or not sender.strip():
            raise ValueError("Resend API key and sender are required")
        if timeout_seconds <= 0 or max_response_bytes < 1 or retry_attempts < 1:
            raise ValueError("Resend request bounds must be positive")
        if retry_backoff_seconds < 0:
            raise ValueError("Resend retry backoff cannot be negative")
        self._api_key = api_key
        self._sender = sender
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._max_response_bytes = max_response_bytes
        self._retry_attempts = retry_attempts
        self._retry_backoff_seconds = retry_backoff_seconds
        self._client = client

    async def send(self, notification: Notification) -> NotificationResult:
        """Send with bounded transient retries and the durable intent's stable key."""
        if notification.channel != "email":
            return _failed("unsupported_channel", "notification channel is not email")
        if self._client is not None:
            return await self._send_with_client(self._client, notification)
        timeout = httpx.Timeout(self._timeout_seconds)
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            headers={"User-Agent": "job-notifier-email/0.1"},
        ) as client:
            return await self._send_with_client(client, notification)

    async def _send_with_client(
        self,
        client: httpx.AsyncClient,
        notification: Notification,
    ) -> NotificationResult:
        last_result = _failed("resend_request_failed", "email provider request failed")
        for attempt in range(1, self._retry_attempts + 1):
            outcome = await self._attempt(client, notification)
            last_result = outcome.result
            if not outcome.retryable or attempt == self._retry_attempts:
                return last_result
            if self._retry_backoff_seconds:
                await asyncio.sleep(self._retry_backoff_seconds * (2 ** (attempt - 1)))
        return last_result

    async def _attempt(
        self,
        client: httpx.AsyncClient,
        notification: Notification,
    ) -> _AttemptOutcome:
        try:
            async with client.stream(
                "POST",
                f"{self._base_url}/emails",
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                    "Idempotency-Key": notification.idempotency_key,
                },
                json={
                    "from": self._sender,
                    "to": [notification.destination],
                    "subject": notification.subject,
                    "html": notification.body,
                },
                timeout=self._timeout_seconds,
            ) as response:
                content_length = response.headers.get("content-length")
                if content_length is not None:
                    try:
                        if int(content_length) > self._max_response_bytes:
                            return _outcome(
                                "resend_response_too_large",
                                "email provider response exceeded the byte limit",
                            )
                    except ValueError:
                        return _outcome(
                            "resend_response_invalid",
                            "email provider returned an invalid content length",
                        )
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self._max_response_bytes:
                        return _outcome(
                            "resend_response_too_large",
                            "email provider response exceeded the byte limit",
                        )
                status_code = response.status_code
        except httpx.TimeoutException:
            return _outcome("resend_timeout", "email provider request timed out", retryable=True)
        except httpx.RequestError:
            return _outcome(
                "resend_request_failed",
                "email provider request failed",
                retryable=True,
            )

        if status_code == 429:
            return _outcome(
                "resend_rate_limited",
                "email provider rate limited the request",
                retryable=True,
            )
        if status_code >= 500:
            return _outcome(
                "resend_server_error",
                f"email provider returned HTTP {status_code}",
                retryable=True,
            )
        if status_code < 200 or status_code >= 300:
            return _outcome(
                "resend_rejected",
                f"email provider returned HTTP {status_code}",
            )
        try:
            parsed = _ResendResponse.model_validate(json.loads(body))
        except (TypeError, ValueError, ValidationError):
            return _outcome(
                "resend_response_invalid",
                "email provider returned an invalid success response",
            )
        return _AttemptOutcome(
            result=NotificationResult(
                status=NotificationStatus.SENT,
                provider_message_id=parsed.id,
            ),
            retryable=False,
        )


def _outcome(code: str, message: str, *, retryable: bool = False) -> _AttemptOutcome:
    return _AttemptOutcome(result=_failed(code, message), retryable=retryable)


def _failed(code: str, message: str) -> NotificationResult:
    return NotificationResult(
        status=NotificationStatus.FAILED,
        error_code=code,
        error_message=message,
    )
