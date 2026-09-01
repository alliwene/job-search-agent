"""Tests for the single settings interpretation boundary."""

import pytest
from pydantic import ValidationError

from job_notifier.config import (
    AuthSettings,
    DatabaseSettings,
    Environment,
    LangSmithSettings,
    LLMSettings,
    NotificationSettings,
    SchedulingSettings,
    ScoringSettings,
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
    monkeypatch.setenv("SCORING_SKILLS_WEIGHT", "25")
    monkeypatch.setenv("SCORING_EXPERIENCE_WEIGHT", "25")

    settings = Settings()

    assert settings.environment is Environment.TEST
    assert (
        settings.database.url.get_secret_value()
        == "postgresql+asyncpg://alice:private@db.example.test/jobs"
    )
    assert settings.search.max_queries == 12
    assert settings.scoring.skills_weight == 25
    assert settings.scoring.experience_weight == 25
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


def test_openai_client_factory_uses_configured_compatible_api_base() -> None:
    settings = LLMSettings(
        _env_file=None,
        provider="openai",
        api_key="secret",
        base_url="https://api.hcnsec.cn/v1/",
        query_model="auto",
        scoring_model="auto",
        summarization_model="auto",
        profile_extraction_model="auto",
    )

    client = create_openai_client(settings)

    assert settings.base_url == "https://api.hcnsec.cn/v1"
    assert str(client.base_url) == "https://api.hcnsec.cn/v1/"
    assert settings.query_model == "auto"
    assert settings.scoring_model == "auto"
    assert settings.summarization_model == "auto"
    assert settings.profile_extraction_model == "auto"


def test_production_settings_require_profile_extraction_model() -> None:
    auth = AuthSettings(
        _env_file=None,
        required=True,
        issuer="https://tenant.example.test",
        audience="https://api.example.test",
        jwks_url="https://tenant.example.test/.well-known/jwks.json",
    )
    llm = LLMSettings(
        _env_file=None,
        api_key="secret",
        query_model="auto",
        scoring_model="auto",
        summarization_model="auto",
        profile_extraction_model="",
    )

    with pytest.raises(ValidationError, match="PROFILE_EXTRACTION_MODEL"):
        Settings(
            _env_file=None,
            environment=Environment.PRODUCTION,
            auth=auth,
            llm=llm,
        )


def test_llm_settings_reject_invalid_compatible_api_base() -> None:
    with pytest.raises(ValidationError, match="OPENAI_BASE_URL"):
        LLMSettings(_env_file=None, base_url="not-a-url")


def test_search_provider_settings_normalize_country_and_validate_rate_policy() -> None:
    settings = SearchSettings(
        adzuna_country="us",
        serpapi_country="ng",
        himalayas_country="za",
        jooble_country="ng",
        serpapi_language="EN",
        adzuna_minimum_interval_seconds=0.5,
    )

    assert settings.adzuna_country == "US"
    assert settings.serpapi_country == "NG"
    assert settings.himalayas_country == "ZA"
    assert settings.jooble_country == "NG"
    assert settings.jooble_base_url == "https://ng.jooble.org"
    assert settings.serpapi_language == "en"
    assert settings.serpapi_timeout_seconds == 60
    assert settings.adzuna_minimum_interval_seconds == 0.5

    with pytest.raises(ValidationError, match="adzuna_country"):
        SearchSettings(adzuna_country="123")
    with pytest.raises(ValidationError, match="JOOBLE_BASE_URL"):
        SearchSettings(jooble_base_url="not-a-url")


def test_scoring_settings_require_weights_to_total_one_hundred() -> None:
    settings = ScoringSettings(skills_weight=25, experience_weight=25)

    assert settings.skills_weight == 25
    assert settings.experience_weight == 25

    with pytest.raises(ValidationError, match="total 100"):
        ScoringSettings(skills_weight=29)


def test_langsmith_settings_disable_tracing_by_default_and_require_credentials() -> None:
    settings = LangSmithSettings(_env_file=None)

    assert settings.tracing is False
    assert settings.hide_inputs is False
    assert settings.hide_outputs is False
    assert settings.include_search_content is False

    with pytest.raises(ValidationError, match="LANGSMITH_API_KEY"):
        LangSmithSettings(_env_file=None, tracing=True, api_key=None)

    with pytest.raises(ValidationError, match="absolute HTTP"):
        LangSmithSettings(_env_file=None, endpoint="not-a-url")


def test_email_delivery_is_opt_in_and_requires_resend_credentials() -> None:
    disabled = NotificationSettings(_env_file=None)

    assert disabled.enabled is False
    with pytest.raises(ValidationError, match="RESEND_API_KEY"):
        NotificationSettings(
            _env_file=None,
            enabled=True,
            api_key=None,
            sender="Job Notifier <jobs@example.test>",
        )
    with pytest.raises(ValidationError, match="EMAIL_FROM"):
        NotificationSettings(
            _env_file=None,
            enabled=True,
            api_key="secret",
            sender="",
        )

    configured = NotificationSettings(
        _env_file=None,
        enabled=True,
        provider="RESEND",
        api_key="secret",
        sender="Job Notifier <jobs@example.test>",
    )
    assert configured.provider == "resend"
    assert "secret" not in repr(configured)


def test_scheduler_claim_lease_must_outlast_bounded_run() -> None:
    settings = SchedulingSettings(
        run_timeout_seconds=120,
        claim_lease_seconds=180,
    )

    assert settings.max_concurrency == 4
    with pytest.raises(ValidationError, match="claim lease"):
        SchedulingSettings(run_timeout_seconds=120, claim_lease_seconds=120)


def test_auth_settings_fail_closed_for_incomplete_or_production_configuration() -> None:
    with pytest.raises(ValidationError, match="AUTH0_ISSUER"):
        AuthSettings(_env_file=None, required=True)

    with pytest.raises(ValidationError, match="RS256"):
        AuthSettings(_env_file=None, algorithm="HS256")

    with pytest.raises(ValidationError, match="AUTH_REQUIRED"):
        Settings(
            _env_file=None,
            environment=Environment.PRODUCTION,
            auth=AuthSettings(_env_file=None, required=False),
        )

    configured = AuthSettings(
        _env_file=None,
        required=True,
        issuer="https://tenant.example.test",
        audience="https://api.example.test",
        jwks_url="https://tenant.example.test/.well-known/jwks.json",
    )
    assert configured.issuer == "https://tenant.example.test/"

    with pytest.raises(ValidationError, match="must use HTTPS"):
        Settings(
            _env_file=None,
            environment=Environment.PRODUCTION,
            auth=AuthSettings(
                _env_file=None,
                required=True,
                issuer="http://tenant.example.test/",
                audience="https://api.example.test",
                jwks_url="http://tenant.example.test/.well-known/jwks.json",
            ),
        )
