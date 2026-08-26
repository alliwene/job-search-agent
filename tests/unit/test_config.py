"""Tests for the single settings interpretation boundary."""

import pytest
from pydantic import ValidationError

from job_notifier.config import DatabaseSettings, Environment, Settings


def test_settings_load_flat_environment_into_nested_tree(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql://alice:private@db.example.test/jobs")
    monkeypatch.setenv("MAX_SEARCH_QUERIES", "12")
    monkeypatch.setenv("OPENAI_API_KEY", "top-secret")

    settings = Settings()

    assert settings.environment is Environment.TEST
    assert (
        settings.database.url.get_secret_value()
        == "postgresql+asyncpg://alice:private@db.example.test/jobs"
    )
    assert settings.search.max_queries == 12
    assert settings.llm.api_key is not None
    assert settings.llm.api_key.get_secret_value() == "top-secret"
    assert "top-secret" not in repr(settings)
    assert "private" not in repr(settings)


def test_database_settings_reject_non_postgres_urls() -> None:
    with pytest.raises(ValidationError, match="must use PostgreSQL"):
        DatabaseSettings(url="sqlite+aiosqlite:///local.db")


def test_settings_validate_log_level() -> None:
    with pytest.raises(ValidationError, match="LOG_LEVEL"):
        Settings(log_level="verbose")
