"""Shared safeguards for the non-live test suite."""

import pytest


@pytest.fixture(autouse=True)
def disable_live_langsmith_tracing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep unit and contract tests from exporting traces from a developer shell."""
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
