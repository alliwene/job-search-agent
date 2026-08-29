"""Structured JSON application logging with isolated per-run context."""

import json
import logging as stdlib_logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from types import TracebackType
from uuid import UUID

from job_notifier.config import Settings

LogContextValue = str | int | float | bool | UUID | None
LogContext = Mapping[str, LogContextValue]

_LOG_CONTEXT: ContextVar[LogContext | None] = ContextVar("job_notifier_log_context", default=None)
_RESERVED_RECORD_FIELDS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)
_SENSITIVE_KEY_FRAGMENTS = ("api_key", "authorization", "password", "secret", "token")


def _is_sensitive(key: str) -> bool:
    normalized = key.casefold()
    return any(fragment in normalized for fragment in _SENSITIVE_KEY_FRAGMENTS)


class JsonFormatter(stdlib_logging.Formatter):
    """Render operational logs as one JSON object per line."""

    def __init__(self, *, service: str, environment: str) -> None:
        super().__init__()
        self._service = service
        self._environment = environment

    def format(self, record: stdlib_logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "service": self._service,
            "environment": self._environment,
            "logger": record.name,
            "message": record.getMessage(),
        }
        context = _LOG_CONTEXT.get()
        if context:
            payload.update({key: value for key, value in context.items() if value is not None})

        for key, value in record.__dict__.items():
            if key not in _RESERVED_RECORD_FIELDS and not key.startswith("_"):
                payload[key] = "[REDACTED]" if _is_sensitive(key) else value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)

        return json.dumps(payload, default=str, separators=(",", ":"), sort_keys=True)


def configure_logging(settings: Settings) -> stdlib_logging.Logger:
    """Configure the process logger once at the application composition root."""
    handler = stdlib_logging.StreamHandler()
    handler.setFormatter(
        JsonFormatter(
            service=settings.service_name,
            environment=settings.environment.value,
        )
    )

    root_logger = stdlib_logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(settings.log_level)
    # HTTP client request lines may contain provider credentials in mandatory query parameters.
    stdlib_logging.getLogger("httpx").setLevel(stdlib_logging.WARNING)
    stdlib_logging.getLogger("httpcore").setLevel(stdlib_logging.WARNING)
    return stdlib_logging.getLogger(settings.service_name)


@contextmanager
def bind_log_context(**values: LogContextValue) -> Iterator[None]:
    """Add identifiers to logs for the current async/thread context only."""
    current = _LOG_CONTEXT.get() or {}
    token = _LOG_CONTEXT.set({**current, **values})
    try:
        yield
    finally:
        _LOG_CONTEXT.reset(token)


def format_exception(
    exception_type: type[BaseException],
    exception: BaseException,
    traceback: TracebackType | None,
) -> str:
    """Expose a typed wrapper useful to callers that need explicit exception formatting."""
    formatter = stdlib_logging.Formatter()
    return formatter.formatException((exception_type, exception, traceback))
