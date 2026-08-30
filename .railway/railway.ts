import {
  defineRailway,
  group,
  postgres,
  preserve,
  project,
  service,
} from "railway/iac";

const runtimeEnvironment = {
  APP_ENV: "production",
  LOG_LEVEL: "INFO",
  CONFIGURATION_VERSION: "phase-13-v1",
  LLM_PROVIDER: "openai",
  OPENAI_BASE_URL: "https://openrouter.ai/api/v1",
  QUERY_MODEL: "openai/gpt-5.4-nano",
  SCORING_MODEL: "openai/gpt-5.4-nano",
  SUMMARIZATION_MODEL: "openai/gpt-5-nano",
  PROFILE_EXTRACTION_MODEL: "openai/gpt-5.4-nano",
  EMAIL_ENABLED: "true",
  EMAIL_PROVIDER: "resend",
  AUTH_REQUIRED: "true",
  AUTH_PROVIDER: "auth0",
  AUTH0_ALGORITHM: "RS256",
  AUTH_AUTO_PROVISION_USERS: "true",
  SERPAPI_COUNTRY: "NG",
  SERPAPI_LOCATION: "Nigeria",
  SERPAPI_LANGUAGE: "en",
  SERPAPI_MAX_RESULTS: "10",
  SERPAPI_TIMEOUT_SECONDS: "60",
  HIMALAYAS_ENABLED: "true",
  HIMALAYAS_COUNTRY: "NG",
  HIMALAYAS_MAX_RESULTS: "20",
  ADZUNA_ENABLED: "true",
  MAX_SEARCH_QUERIES: "8",
  ADZUNA_MAX_RESULTS: "50",
  MAX_JOBS_TO_SCORE_PER_RUN: "30",
  MAX_SCORING_CONCURRENCY: "5",
  MAX_SELECTED_JOBS_PER_RUN: "10",
  MAX_LLM_CALLS_PER_RUN: "32",
  MAX_LLM_INPUT_TOKENS_PER_RUN: "500000",
  MAX_LLM_OUTPUT_TOKENS_PER_RUN: "100000",
  MAX_ESTIMATED_LLM_COST_USD_PER_RUN: "5.00",
  SCHEDULER_BATCH_SIZE: "25",
  SCHEDULER_MAX_CONCURRENCY: "4",
  SCHEDULER_RUN_TIMEOUT_SECONDS: "1200",
  SCHEDULER_CLAIM_LEASE_SECONDS: "1500",
} as const;

const managedValues = {
  OPENAI_API_KEY: preserve(),
  LLM_INPUT_COST_USD_PER_MILLION_TOKENS: preserve(),
  LLM_OUTPUT_COST_USD_PER_MILLION_TOKENS: preserve(),
  SERPAPI_ENABLED: preserve(),
  SERPAPI_API_KEY: preserve(),
  ADZUNA_APP_ID: preserve(),
  ADZUNA_APP_KEY: preserve(),
  ADZUNA_COUNTRY: preserve(),
  LANGSMITH_TRACING: preserve(),
  LANGSMITH_API_KEY: preserve(),
  LANGSMITH_PROJECT: preserve(),
  LANGSMITH_ENDPOINT: preserve(),
  LANGSMITH_WORKSPACE_ID: preserve(),
  LANGSMITH_HIDE_INPUTS: preserve(),
  LANGSMITH_HIDE_OUTPUTS: preserve(),
  LANGSMITH_INCLUDE_SEARCH_CONTENT: preserve(),
  RESEND_API_KEY: preserve(),
  EMAIL_FROM: preserve(),
  AUTH0_ISSUER: preserve(),
  AUTH0_AUDIENCE: preserve(),
  AUTH0_JWKS_URL: preserve(),
} as const;

export default defineRailway(() => {
  const database = postgres("postgres");
  const sharedEnvironment = {
    ...runtimeEnvironment,
    ...managedValues,
    DATABASE_URL: database.env.DATABASE_URL,
  };

  const api = service("job-notifier-api", {
    build: {
      builder: "DOCKERFILE",
      dockerfilePath: "Dockerfile",
    },
    start: "job-notifier api",
    preDeploy: "alembic upgrade head",
    healthcheck: "/health/ready",
    healthcheckTimeout: 30,
    replicas: 1,
    deploy: {
      restartPolicyType: "ON_FAILURE",
      restartPolicyMaxRetries: 5,
    },
    env: {
      ...sharedEnvironment,
      API_HOST: "0.0.0.0",
      MONITORING_ENABLED: "true",
      MONITORING_API_KEY: preserve(),
      MONITORING_LOOKBACK_DAYS: "7",
    },
  });

  const dispatcher = service("job-notifier-dispatcher", {
    build: {
      builder: "DOCKERFILE",
      dockerfilePath: "Dockerfile",
    },
    start: "job-notifier dispatch-due",
    replicas: 1,
    deploy: {
      cronSchedule: "0 * * * 1",
      restartPolicyType: "NEVER",
    },
    env: sharedEnvironment,
  });

  return project("job-search-agent", {
    resources: group("Job notifier", [database, api, dispatcher]),
  });
});
