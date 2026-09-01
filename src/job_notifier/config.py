"""Centralized application configuration backed by Pydantic Settings."""

from decimal import Decimal
from enum import StrEnum
from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

from job_notifier.constants import APPLICATION_NAME, CONFIGURATION_VERSION


class Environment(StrEnum):
    """Supported application environments."""

    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class EnvironmentSettings(BaseSettings):
    """Base settings behavior shared by nested configuration groups."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)


class DatabaseSettings(EnvironmentSettings):
    """PostgreSQL connection and pool configuration."""

    url: SecretStr = Field(
        default=SecretStr("postgresql://postgres:postgres@localhost:5432/job_notifier"),
        validation_alias="DATABASE_URL",
    )
    echo: bool = Field(default=False, validation_alias="DATABASE_ECHO")
    pool_size: int = Field(default=5, ge=1, validation_alias="DATABASE_POOL_SIZE")
    max_overflow: int = Field(default=10, ge=0, validation_alias="DATABASE_MAX_OVERFLOW")
    pool_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        validation_alias="DATABASE_POOL_TIMEOUT_SECONDS",
    )

    @field_validator("url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> SecretStr:
        raw_value = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(raw_value, str):
            raise ValueError("DATABASE_URL must be a string")
        parsed = make_url(raw_value)
        if parsed.drivername not in {"postgres", "postgresql", "postgresql+asyncpg"}:
            raise ValueError("DATABASE_URL must use PostgreSQL")
        async_url = parsed.set(drivername="postgresql+asyncpg")
        return SecretStr(async_url.render_as_string(hide_password=False))

    @property
    def sqlalchemy_url(self) -> str:
        """Reveal the validated DSN only at the SQLAlchemy composition boundary."""
        return self.url.get_secret_value()


class LLMSettings(EnvironmentSettings):
    """Logical model roles and LLM execution limits."""

    provider: str = Field(default="openai", validation_alias="LLM_PROVIDER")
    api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias="OPENAI_BASE_URL",
    )
    query_model: str = Field(default="", validation_alias="QUERY_MODEL")
    scoring_model: str = Field(default="", validation_alias="SCORING_MODEL")
    summarization_model: str = Field(default="", validation_alias="SUMMARIZATION_MODEL")
    profile_extraction_model: str = Field(default="", validation_alias="PROFILE_EXTRACTION_MODEL")
    profile_extraction_max_output_tokens: int = Field(
        default=4_096,
        ge=256,
        le=32_000,
        validation_alias="PROFILE_EXTRACTION_MAX_OUTPUT_TOKENS",
    )
    query_generation_max_output_tokens: int = Field(
        default=2_048,
        ge=256,
        le=32_000,
        validation_alias="QUERY_GENERATION_MAX_OUTPUT_TOKENS",
    )
    temperature: float = Field(default=0.0, ge=0, le=2, validation_alias="LLM_TEMPERATURE")
    max_concurrency: int = Field(
        default=5, ge=1, le=100, validation_alias="MAX_SCORING_CONCURRENCY"
    )
    timeout_seconds: float = Field(default=60.0, gt=0, validation_alias="LLM_TIMEOUT_SECONDS")

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("OPENAI_BASE_URL must be an absolute HTTP(S) URL")
        return value.rstrip("/")


class LangSmithSettings(EnvironmentSettings):
    """Tracing settings, disabled by default for privacy and local development."""

    tracing: bool = Field(default=False, validation_alias="LANGSMITH_TRACING")
    api_key: SecretStr | None = Field(default=None, validation_alias="LANGSMITH_API_KEY")
    project: str = Field(
        default="job-notifier-dev",
        min_length=1,
        validation_alias="LANGSMITH_PROJECT",
    )
    endpoint: str = Field(
        default="https://api.smith.langchain.com",
        validation_alias="LANGSMITH_ENDPOINT",
    )
    workspace_id: str | None = Field(
        default=None,
        validation_alias="LANGSMITH_WORKSPACE_ID",
    )
    hide_inputs: bool = Field(default=False, validation_alias="LANGSMITH_HIDE_INPUTS")
    hide_outputs: bool = Field(default=False, validation_alias="LANGSMITH_HIDE_OUTPUTS")
    include_search_content: bool = Field(
        default=False,
        validation_alias="LANGSMITH_INCLUDE_SEARCH_CONTENT",
    )
    timeout_seconds: float = Field(
        default=10.0,
        gt=0,
        validation_alias="LANGSMITH_TIMEOUT_SECONDS",
    )

    @field_validator("endpoint")
    @classmethod
    def validate_endpoint(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("LANGSMITH_ENDPOINT must be an absolute HTTP(S) URL")
        return value.rstrip("/")

    @model_validator(mode="after")
    def validate_tracing_credentials(self) -> "LangSmithSettings":
        if self.tracing and (self.api_key is None or not self.api_key.get_secret_value().strip()):
            raise ValueError("LANGSMITH_API_KEY is required when LANGSMITH_TRACING is true")
        return self


class SearchSettings(EnvironmentSettings):
    """Global search bounds and external provider credentials."""

    serpapi_api_key: SecretStr | None = Field(default=None, validation_alias="SERPAPI_API_KEY")
    serpapi_enabled: bool = Field(default=False, validation_alias="SERPAPI_ENABLED")
    serpapi_country: str = Field(
        default="NG",
        min_length=2,
        max_length=2,
        validation_alias="SERPAPI_COUNTRY",
    )
    serpapi_location: str = Field(
        default="Nigeria",
        min_length=1,
        max_length=200,
        validation_alias="SERPAPI_LOCATION",
    )
    serpapi_language: str = Field(
        default="en",
        min_length=2,
        max_length=2,
        validation_alias="SERPAPI_LANGUAGE",
    )
    serpapi_priority: int = Field(default=50, ge=0, validation_alias="SERPAPI_PRIORITY")
    serpapi_max_results: int = Field(
        default=10,
        ge=1,
        le=10,
        validation_alias="SERPAPI_MAX_RESULTS",
    )
    serpapi_max_response_bytes: int = Field(
        default=5_000_000,
        ge=1_000,
        validation_alias="SERPAPI_MAX_RESPONSE_BYTES",
    )
    serpapi_minimum_interval_seconds: float = Field(
        default=0.25,
        ge=0,
        validation_alias="SERPAPI_MINIMUM_INTERVAL_SECONDS",
    )
    serpapi_timeout_seconds: float = Field(
        default=60.0,
        gt=0,
        validation_alias="SERPAPI_TIMEOUT_SECONDS",
    )
    jooble_api_key: SecretStr | None = Field(default=None, validation_alias="JOOBLE_API_KEY")
    jooble_enabled: bool = Field(default=False, validation_alias="JOOBLE_ENABLED")
    jooble_base_url: str = Field(
        default="https://ng.jooble.org",
        validation_alias="JOOBLE_BASE_URL",
    )
    jooble_country: str = Field(
        default="NG",
        min_length=2,
        max_length=2,
        validation_alias="JOOBLE_COUNTRY",
    )
    jooble_location: str = Field(
        default="Nigeria",
        min_length=1,
        max_length=200,
        validation_alias="JOOBLE_LOCATION",
    )
    jooble_priority: int = Field(default=60, ge=0, validation_alias="JOOBLE_PRIORITY")
    jooble_max_results: int = Field(
        default=20,
        ge=1,
        le=100,
        validation_alias="JOOBLE_MAX_RESULTS",
    )
    jooble_max_response_bytes: int = Field(
        default=5_000_000,
        ge=1_000,
        validation_alias="JOOBLE_MAX_RESPONSE_BYTES",
    )
    jooble_minimum_interval_seconds: float = Field(
        default=1.0,
        ge=0,
        validation_alias="JOOBLE_MINIMUM_INTERVAL_SECONDS",
    )
    jooble_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        validation_alias="JOOBLE_TIMEOUT_SECONDS",
    )
    himalayas_enabled: bool = Field(default=False, validation_alias="HIMALAYAS_ENABLED")
    himalayas_country: str = Field(
        default="NG",
        min_length=2,
        max_length=2,
        validation_alias="HIMALAYAS_COUNTRY",
    )
    himalayas_priority: int = Field(default=75, ge=0, validation_alias="HIMALAYAS_PRIORITY")
    himalayas_max_results: int = Field(
        default=20,
        ge=1,
        le=20,
        validation_alias="HIMALAYAS_MAX_RESULTS",
    )
    himalayas_max_response_bytes: int = Field(
        default=5_000_000,
        ge=1_000,
        validation_alias="HIMALAYAS_MAX_RESPONSE_BYTES",
    )
    himalayas_minimum_interval_seconds: float = Field(
        default=1.0,
        ge=0,
        validation_alias="HIMALAYAS_MINIMUM_INTERVAL_SECONDS",
    )
    adzuna_app_id: SecretStr | None = Field(default=None, validation_alias="ADZUNA_APP_ID")
    adzuna_app_key: SecretStr | None = Field(default=None, validation_alias="ADZUNA_APP_KEY")
    adzuna_enabled: bool = Field(default=False, validation_alias="ADZUNA_ENABLED")
    adzuna_country: str = Field(
        default="GB",
        min_length=2,
        max_length=2,
        validation_alias="ADZUNA_COUNTRY",
    )
    adzuna_priority: int = Field(default=100, ge=0, validation_alias="ADZUNA_PRIORITY")
    adzuna_max_results: int = Field(
        default=50,
        ge=1,
        le=500,
        validation_alias="ADZUNA_MAX_RESULTS",
    )
    adzuna_max_response_bytes: int = Field(
        default=5_000_000,
        ge=1_000,
        validation_alias="ADZUNA_MAX_RESPONSE_BYTES",
    )
    adzuna_minimum_interval_seconds: float = Field(
        default=1.0,
        ge=0,
        validation_alias="ADZUNA_MINIMUM_INTERVAL_SECONDS",
    )
    max_queries: int = Field(default=8, ge=1, le=50, validation_alias="MAX_SEARCH_QUERIES")
    max_results_per_query: int = Field(
        default=50,
        ge=1,
        le=500,
        validation_alias="MAX_RESULTS_PER_QUERY",
    )
    max_jobs_to_score: int = Field(
        default=30,
        ge=1,
        le=500,
        validation_alias=AliasChoices("MAX_JOBS_TO_SCORE_PER_RUN", "MAX_JOBS_TO_SCORE"),
    )
    historical_job_lookback_days: int = Field(
        default=365,
        ge=1,
        le=3_650,
        validation_alias="HISTORICAL_JOB_LOOKBACK_DAYS",
    )
    max_historical_jobs: int = Field(
        default=10_000,
        ge=1,
        le=100_000,
        validation_alias="MAX_HISTORICAL_JOBS",
    )
    connect_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        validation_alias="SEARCH_CONNECT_TIMEOUT_SECONDS",
    )
    read_timeout_seconds: float = Field(
        default=20.0,
        gt=0,
        validation_alias="SEARCH_READ_TIMEOUT_SECONDS",
    )
    provider_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        validation_alias="SEARCH_PROVIDER_TIMEOUT_SECONDS",
    )
    default_minimum_score: int = Field(
        default=75,
        ge=0,
        le=100,
        validation_alias="DEFAULT_MINIMUM_SCORE",
    )

    @field_validator(
        "adzuna_country",
        "serpapi_country",
        "himalayas_country",
        "jooble_country",
    )
    @classmethod
    def normalize_provider_country(cls, value: str) -> str:
        if not value.isalpha():
            raise ValueError("provider country must be a two-letter country code")
        return value.upper()

    @field_validator("serpapi_language")
    @classmethod
    def normalize_serpapi_language(cls, value: str) -> str:
        if not value.isalpha():
            raise ValueError("SERPAPI_LANGUAGE must be a two-letter language code")
        return value.casefold()

    @field_validator("jooble_base_url")
    @classmethod
    def validate_jooble_base_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("JOOBLE_BASE_URL must be an absolute HTTP(S) URL")
        return value.rstrip("/")


class NotificationSettings(EnvironmentSettings):
    """Notification channel selection and credentials."""

    enabled: bool = Field(default=False, validation_alias="EMAIL_ENABLED")
    provider: str = Field(default="resend", validation_alias="EMAIL_PROVIDER")
    api_key: SecretStr | None = Field(default=None, validation_alias="RESEND_API_KEY")
    sender: str = Field(default="", max_length=500, validation_alias="EMAIL_FROM")
    base_url: str = Field(
        default="https://api.resend.com",
        validation_alias="RESEND_BASE_URL",
    )
    timeout_seconds: float = Field(
        default=10.0,
        gt=0,
        validation_alias="RESEND_TIMEOUT_SECONDS",
    )
    max_response_bytes: int = Field(
        default=1_000_000,
        ge=1,
        validation_alias="RESEND_MAX_RESPONSE_BYTES",
    )
    retry_attempts: int = Field(
        default=3,
        ge=1,
        le=5,
        validation_alias="RESEND_RETRY_ATTEMPTS",
    )
    retry_backoff_seconds: float = Field(
        default=0.5,
        ge=0,
        le=30,
        validation_alias="RESEND_RETRY_BACKOFF_SECONDS",
    )

    @field_validator("provider")
    @classmethod
    def normalize_provider(cls, value: str) -> str:
        return value.casefold()

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("RESEND_BASE_URL must be an absolute HTTP(S) URL")
        return value.rstrip("/")

    @model_validator(mode="after")
    def validate_enabled_provider(self) -> "NotificationSettings":
        if not self.enabled:
            return self
        if self.provider != "resend":
            raise ValueError("EMAIL_PROVIDER must be resend when email delivery is enabled")
        if self.api_key is None or not self.api_key.get_secret_value().strip():
            raise ValueError("RESEND_API_KEY is required when email delivery is enabled")
        if not self.sender.strip():
            raise ValueError("EMAIL_FROM is required when email delivery is enabled")
        return self


class ScoringSettings(EnvironmentSettings):
    """Version-one scoring weights, output limits, and selection bounds."""

    skills_weight: int = Field(
        default=30,
        ge=0,
        le=100,
        validation_alias=AliasChoices("SCORING_SKILLS_WEIGHT", "SKILLS_WEIGHT"),
    )
    experience_weight: int = Field(
        default=20,
        ge=0,
        le=100,
        validation_alias=AliasChoices("SCORING_EXPERIENCE_WEIGHT", "EXPERIENCE_WEIGHT"),
    )
    title_weight: int = Field(
        default=15,
        ge=0,
        le=100,
        validation_alias=AliasChoices("SCORING_TITLE_WEIGHT", "TITLE_WEIGHT"),
    )
    seniority_weight: int = Field(
        default=10,
        ge=0,
        le=100,
        validation_alias=AliasChoices("SCORING_SENIORITY_WEIGHT", "SENIORITY_WEIGHT"),
    )
    industry_weight: int = Field(
        default=10,
        ge=0,
        le=100,
        validation_alias=AliasChoices("SCORING_INDUSTRY_WEIGHT", "INDUSTRY_WEIGHT"),
    )
    location_weight: int = Field(
        default=5,
        ge=0,
        le=100,
        validation_alias=AliasChoices("SCORING_LOCATION_WEIGHT", "LOCATION_WEIGHT"),
    )
    compensation_weight: int = Field(
        default=5,
        ge=0,
        le=100,
        validation_alias=AliasChoices("SCORING_COMPENSATION_WEIGHT", "COMPENSATION_WEIGHT"),
    )
    trajectory_weight: int = Field(
        default=5,
        ge=0,
        le=100,
        validation_alias=AliasChoices("SCORING_TRAJECTORY_WEIGHT", "TRAJECTORY_WEIGHT"),
    )
    max_output_tokens: int = Field(
        default=2_048,
        ge=256,
        le=32_000,
        validation_alias="SCORING_MAX_OUTPUT_TOKENS",
    )
    max_selected_jobs: int = Field(
        default=10,
        ge=1,
        le=100,
        validation_alias="MAX_SELECTED_JOBS_PER_RUN",
    )

    @model_validator(mode="after")
    def validate_weight_total(self) -> "ScoringSettings":
        weights = (
            self.skills_weight,
            self.experience_weight,
            self.title_weight,
            self.seniority_weight,
            self.industry_weight,
            self.location_weight,
            self.compensation_weight,
            self.trajectory_weight,
        )
        if sum(weights) != 100:
            raise ValueError("scoring weights must total 100")
        return self


class SchedulingSettings(EnvironmentSettings):
    """Dispatcher safety bounds."""

    batch_size: int = Field(default=25, ge=1, le=1_000, validation_alias="SCHEDULER_BATCH_SIZE")
    max_concurrency: int = Field(
        default=4,
        ge=1,
        le=100,
        validation_alias="SCHEDULER_MAX_CONCURRENCY",
    )
    run_timeout_seconds: float = Field(
        default=1_200,
        gt=0,
        validation_alias="SCHEDULER_RUN_TIMEOUT_SECONDS",
    )
    claim_lease_seconds: float = Field(
        default=1_500,
        gt=0,
        validation_alias="SCHEDULER_CLAIM_LEASE_SECONDS",
    )

    @model_validator(mode="after")
    def validate_claim_lease(self) -> "SchedulingSettings":
        if self.claim_lease_seconds <= self.run_timeout_seconds:
            raise ValueError("scheduler claim lease must exceed the run timeout")
        return self


class ServerSettings(EnvironmentSettings):
    """HTTP listener and operational probe configuration."""

    host: str = Field(default="127.0.0.1", validation_alias="API_HOST")
    port: int = Field(
        default=8000,
        ge=1,
        le=65_535,
        validation_alias=AliasChoices("PORT", "API_PORT"),
    )
    healthcheck_timeout_seconds: float = Field(
        default=3.0,
        gt=0,
        le=30,
        validation_alias="HEALTHCHECK_TIMEOUT_SECONDS",
    )


class CostGuardSettings(EnvironmentSettings):
    """Hard per-search-run ceilings and model-price inputs for spend control."""

    max_llm_calls_per_run: int = Field(
        default=32,
        ge=1,
        le=1_000,
        validation_alias="MAX_LLM_CALLS_PER_RUN",
    )
    max_llm_input_tokens_per_run: int = Field(
        default=500_000,
        ge=1,
        validation_alias="MAX_LLM_INPUT_TOKENS_PER_RUN",
    )
    max_llm_output_tokens_per_run: int = Field(
        default=100_000,
        ge=1,
        validation_alias="MAX_LLM_OUTPUT_TOKENS_PER_RUN",
    )
    max_estimated_cost_usd_per_run: Decimal = Field(
        default=Decimal("5.00"),
        gt=0,
        validation_alias="MAX_ESTIMATED_LLM_COST_USD_PER_RUN",
    )
    input_cost_usd_per_million_tokens: Decimal = Field(
        default=Decimal("0"),
        ge=0,
        validation_alias="LLM_INPUT_COST_USD_PER_MILLION_TOKENS",
    )
    output_cost_usd_per_million_tokens: Decimal = Field(
        default=Decimal("0"),
        ge=0,
        validation_alias="LLM_OUTPUT_COST_USD_PER_MILLION_TOKENS",
    )


class MonitoringSettings(EnvironmentSettings):
    """Access policy for aggregate Prometheus business metrics."""

    enabled: bool = Field(default=False, validation_alias="MONITORING_ENABLED")
    api_key: SecretStr | None = Field(default=None, validation_alias="MONITORING_API_KEY")
    lookback_days: int = Field(
        default=7,
        ge=1,
        le=90,
        validation_alias="MONITORING_LOOKBACK_DAYS",
    )

    @model_validator(mode="after")
    def validate_credentials(self) -> "MonitoringSettings":
        if self.enabled and (self.api_key is None or not self.api_key.get_secret_value().strip()):
            raise ValueError("MONITORING_API_KEY is required when monitoring is enabled")
        return self


class AuthSettings(EnvironmentSettings):
    """Fail-closed access-token verification and identity-provisioning policy."""

    required: bool = Field(default=False, validation_alias="AUTH_REQUIRED")
    provider: str = Field(default="auth0", min_length=1, validation_alias="AUTH_PROVIDER")
    issuer: str = Field(default="", validation_alias="AUTH0_ISSUER")
    audience: str = Field(default="", validation_alias="AUTH0_AUDIENCE")
    jwks_url: str = Field(default="", validation_alias="AUTH0_JWKS_URL")
    algorithm: str = Field(default="RS256", validation_alias="AUTH0_ALGORITHM")
    auto_provision_users: bool = Field(
        default=True,
        validation_alias="AUTH_AUTO_PROVISION_USERS",
    )
    jwks_cache_ttl_seconds: float = Field(
        default=300.0,
        gt=0,
        le=86_400,
        validation_alias="AUTH_JWKS_CACHE_TTL_SECONDS",
    )
    jwks_max_keys: int = Field(
        default=10,
        ge=1,
        le=100,
        validation_alias="AUTH_JWKS_MAX_KEYS",
    )
    jwks_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        le=30,
        validation_alias="AUTH_JWKS_TIMEOUT_SECONDS",
    )
    jwks_max_response_bytes: int = Field(
        default=1_000_000,
        ge=1_000,
        le=10_000_000,
        validation_alias="AUTH_JWKS_MAX_RESPONSE_BYTES",
    )
    clock_skew_seconds: int = Field(
        default=30,
        ge=0,
        le=300,
        validation_alias="AUTH_CLOCK_SKEW_SECONDS",
    )

    @field_validator("issuer")
    @classmethod
    def normalize_issuer(cls, value: str) -> str:
        value = value.strip()
        if not value:
            return value
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("AUTH0_ISSUER must be an absolute HTTP(S) URL")
        return value.rstrip("/") + "/"

    @field_validator("provider")
    @classmethod
    def normalize_provider(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("jwks_url")
    @classmethod
    def validate_jwks_url(cls, value: str) -> str:
        value = value.strip()
        if not value:
            return value
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("AUTH0_JWKS_URL must be an absolute HTTP(S) URL")
        return value

    @field_validator("audience")
    @classmethod
    def normalize_audience(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_required_configuration(self) -> "AuthSettings":
        if self.provider != "auth0":
            raise ValueError("AUTH_PROVIDER must be auth0")
        if self.algorithm != "RS256":
            raise ValueError("AUTH0_ALGORITHM must be RS256")
        if self.required and not all((self.issuer, self.audience, self.jwks_url)):
            raise ValueError(
                "AUTH0_ISSUER, AUTH0_AUDIENCE, and AUTH0_JWKS_URL are required when auth is enabled"
            )
        return self


class PersonalizationSettings(EnvironmentSettings):
    """Privacy, size, and network limits for profile-source ingestion."""

    max_resume_bytes: int = Field(
        default=10_000_000,
        ge=1_000,
        validation_alias="MAX_RESUME_BYTES",
    )
    max_extracted_characters: int = Field(
        default=60_000,
        ge=1_000,
        validation_alias="MAX_PROFILE_SOURCE_CHARACTERS",
    )
    max_websites_per_request: int = Field(
        default=5,
        ge=1,
        le=20,
        validation_alias="MAX_WEBSITES_PER_REQUEST",
    )
    max_website_bytes: int = Field(
        default=2_000_000,
        ge=1_000,
        validation_alias="MAX_WEBSITE_BYTES",
    )
    website_connect_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        validation_alias="WEBSITE_CONNECT_TIMEOUT_SECONDS",
    )
    website_read_timeout_seconds: float = Field(
        default=15.0,
        gt=0,
        validation_alias="WEBSITE_READ_TIMEOUT_SECONDS",
    )
    website_max_redirects: int = Field(
        default=3,
        ge=0,
        le=10,
        validation_alias="WEBSITE_MAX_REDIRECTS",
    )
    website_retry_attempts: int = Field(
        default=3,
        ge=1,
        le=5,
        validation_alias="WEBSITE_RETRY_ATTEMPTS",
    )
    website_user_agent: str = Field(
        default="job-notifier-profile-fetcher/0.1",
        validation_alias="WEBSITE_USER_AGENT",
    )


class Settings(EnvironmentSettings):
    """Application configuration root; the only environment interpretation boundary."""

    environment: Environment = Field(
        default=Environment.DEVELOPMENT,
        validation_alias="APP_ENV",
    )
    service_name: str = Field(default=APPLICATION_NAME, validation_alias="SERVICE_NAME")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    configuration_version: str = Field(
        default=CONFIGURATION_VERSION,
        validation_alias="CONFIGURATION_VERSION",
    )
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    langsmith: LangSmithSettings = Field(default_factory=LangSmithSettings)
    search: SearchSettings = Field(default_factory=SearchSettings)
    scoring: ScoringSettings = Field(default_factory=ScoringSettings)
    notifications: NotificationSettings = Field(default_factory=NotificationSettings)
    scheduling: SchedulingSettings = Field(default_factory=SchedulingSettings)
    server: ServerSettings = Field(default_factory=ServerSettings)
    cost_guards: CostGuardSettings = Field(default_factory=CostGuardSettings)
    monitoring: MonitoringSettings = Field(default_factory=MonitoringSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    personalization: PersonalizationSettings = Field(default_factory=PersonalizationSettings)

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
        return normalized

    @model_validator(mode="after")
    def validate_production_configuration(self) -> "Settings":
        if self.environment is Environment.PRODUCTION and not self.auth.required:
            raise ValueError("AUTH_REQUIRED must be true for the production management API")
        if self.environment is Environment.PRODUCTION and (
            urlsplit(self.auth.issuer).scheme != "https"
            or urlsplit(self.auth.jwks_url).scheme != "https"
        ):
            raise ValueError("production Auth0 issuer and JWKS URLs must use HTTPS")
        if (
            self.environment is Environment.PRODUCTION
            and self.notifications.enabled
            and urlsplit(self.notifications.base_url).scheme != "https"
        ):
            raise ValueError("production Resend API URLs must use HTTPS")
        if self.environment is Environment.PRODUCTION:
            required_llm_settings = {
                "OPENAI_API_KEY": (
                    self.llm.api_key.get_secret_value().strip()
                    if self.llm.api_key is not None
                    else ""
                ),
                "QUERY_MODEL": self.llm.query_model.strip(),
                "SCORING_MODEL": self.llm.scoring_model.strip(),
                "SUMMARIZATION_MODEL": self.llm.summarization_model.strip(),
                "PROFILE_EXTRACTION_MODEL": self.llm.profile_extraction_model.strip(),
            }
            missing = [name for name, value in required_llm_settings.items() if not value]
            if missing:
                raise ValueError(
                    f"{', '.join(missing)} must be configured for the production LLM workflow"
                )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Build settings once at the composition root."""
    return Settings()
