"""Tests for JSON operational logs and privacy safeguards."""

import json
import logging
from typing import cast
from uuid import uuid4

from job_notifier.config import Settings
from job_notifier.logging import JsonFormatter, bind_log_context, configure_logging


def test_json_formatter_includes_context_and_redacts_secret_fields() -> None:
    user_id = uuid4()
    record = logging.LogRecord(
        name="job-notifier.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=20,
        msg="provider_call_complete",
        args=(),
        exc_info=None,
    )
    record.provider = "fake"
    record.api_key = "do-not-log"
    formatter = JsonFormatter(service="job-notifier", environment="test")

    with bind_log_context(user_id=user_id, search_run_id=uuid4()):
        payload = cast(dict[str, object], json.loads(formatter.format(record)))

    assert payload["message"] == "provider_call_complete"
    assert payload["user_id"] == str(user_id)
    assert payload["provider"] == "fake"
    assert payload["api_key"] == "[REDACTED]"


def test_log_context_is_reset_after_scope() -> None:
    formatter = JsonFormatter(service="job-notifier", environment="test")
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "done", (), None)

    with bind_log_context(user_id=uuid4()):
        scoped = cast(dict[str, object], json.loads(formatter.format(record)))
    unscoped = cast(dict[str, object], json.loads(formatter.format(record)))

    assert "user_id" in scoped
    assert "user_id" not in unscoped


def test_http_client_request_logging_is_suppressed_to_protect_query_credentials() -> None:
    configure_logging(Settings(environment="test", log_level="DEBUG"))

    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
