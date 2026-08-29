"""Tests for the single settings interpretation boundary."""

import pytest
from pydantic import ValidationError

from job_notifier.config import (
    DatabaseSettings,
    Environment,
    LLMSettings,
    SearchSettings,
    Settings,
)
from job_notifier.exceptions import ConfigurationError
from job_notifier.llm.factory import create_openai_client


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


def test_openai_client_factory_requires_supported_provider_and_api_key() -> None:
    with pytest.raises(ConfigurationError, match="LLM_PROVIDER"):
        create_openai_client(LLMSettings(provider="unsupported", api_key="secret"))

    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        create_openai_client(LLMSettings(provider="openai", api_key=None))


def test_search_provider_settings_normalize_country_and_validate_rate_policy() -> None:
    settings = SearchSettings(
        adzuna_country="us",
        adzuna_minimum_interval_seconds=0.5,
    )

    assert settings.adzuna_country == "US"
    assert settings.adzuna_minimum_interval_seconds == 0.5

    with pytest.raises(ValidationError, match="adzuna_country"):
        SearchSettings(adzuna_country="123")
