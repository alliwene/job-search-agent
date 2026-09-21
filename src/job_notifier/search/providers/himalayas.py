"""Himalayas public remote-jobs API adapter."""

import json
from datetime import UTC, datetime

import httpx
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from job_notifier.domain.enums import (
    EmploymentType,
    RemoteEligibilityScope,
    WorkArrangement,
)
from job_notifier.domain.jobs import (
    JobSearchRequest,
    RawJob,
)
from job_notifier.observability.decorators import trace_boundary
from job_notifier.observability.privacy import (
    safe_provider_search_error,
    safe_provider_search_inputs,
    safe_provider_search_output,
)
from job_notifier.search.exceptions import (
    ProviderConfigurationError,
    ProviderRequestError,
    ProviderResponseError,
    ProviderTimeoutError,
)

HIMALAYAS_PROVIDER_NAME = "himalayas"
_DEFAULT_BASE_URL = "https://himalayas.app"


class _HimalayasModel(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        str_strip_whitespace=True,
        populate_by_name=True,
    )


class _LocationRestriction(_HimalayasModel):
    alpha2: str = Field(min_length=2, max_length=2)
    name: str = Field(min_length=1)


class _HimalayasJob(_HimalayasModel):
    title: str = Field(min_length=1)
    excerpt: str | None = None
    company_name: str = Field(alias="companyName", min_length=1)
    employment_type: str | None = Field(default=None, alias="employmentType")
    min_salary: float | None = Field(default=None, alias="minSalary", ge=0)
    max_salary: float | None = Field(default=None, alias="maxSalary", ge=0)
    salary_period: str | None = Field(default=None, alias="salaryPeriod")
    currency: str | None = None
    location_restrictions: tuple[_LocationRestriction, ...] = Field(
        default=(), alias="locationRestrictions"
    )
    timezone_restrictions: tuple[str, ...] = Field(default=(), alias="timezoneRestrictions")
    categories: tuple[str, ...] = ()
    description: str | None = None
    pub_date: int | float | datetime = Field(alias="pubDate")
    application_link: str = Field(alias="applicationLink", min_length=1)
    guid: str = Field(min_length=1)


class _HimalayasSearchResponse(_HimalayasModel):
    jobs: tuple[_HimalayasJob, ...]


class HimalayasProvider:
    """Search remote roles with explicit country eligibility and no API key."""

    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        default_country: str = "NG",
        request_timeout_seconds: float = 30.0,
        max_response_bytes: int = 5_000_000,
        base_url: str = _DEFAULT_BASE_URL,
    ) -> None:
        if request_timeout_seconds <= 0:
            raise ProviderConfigurationError("Himalayas request timeout must be positive")
        if max_response_bytes < 1:
            raise ProviderConfigurationError("Himalayas response byte limit must be positive")
        country = default_country.strip().upper()
        if len(country) != 2 or not country.isalpha():
            raise ProviderConfigurationError("Himalayas country must be a two-letter code")
        self._client = client
        self._default_country = country
        self._request_timeout_seconds = request_timeout_seconds
        self._max_response_bytes = max_response_bytes
        self._base_url = base_url.rstrip("/")

    @property
    def name(self) -> str:
        return HIMALAYAS_PROVIDER_NAME

    @trace_boundary(
        name="provider.himalayas",
        run_type="tool",
        process_inputs=safe_provider_search_inputs,
        process_outputs=safe_provider_search_output,
        process_error=safe_provider_search_error,
    )
    async def search(self, request: JobSearchRequest) -> tuple[RawJob, ...]:
        """Search jobs that allow the configured country, including worldwide roles."""
        country = request.country or self._default_country
        parameters = {
            "q": request.query.target_title,
            "country": country,
            "exclude_worldwide": "false",
            "sort": "recent",
            "page": "1",
        }
        body = await self._request(parameters)
        try:
            payload = _HimalayasSearchResponse.model_validate(json.loads(body))
            return tuple(_to_raw_job(job) for job in payload.jobs[: min(request.max_results, 20)])
        except (TypeError, ValueError) as error:
            raise ProviderResponseError(
                "Himalayas returned an invalid job-search response"
            ) from error

    async def _request(self, parameters: dict[str, str]) -> bytes:
        try:
            async with self._client.stream(
                "GET",
                f"{self._base_url}/jobs/api/search",
                params=parameters,
                headers={"Accept": "application/json"},
                timeout=self._request_timeout_seconds,
            ) as response:
                response.raise_for_status()
                content_length = response.headers.get("content-length")
                if content_length and int(content_length) > self._max_response_bytes:
                    raise ProviderResponseError("Himalayas response exceeded the byte limit")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self._max_response_bytes:
                        raise ProviderResponseError("Himalayas response exceeded the byte limit")
                return bytes(body)
        except httpx.TimeoutException:
            raise ProviderTimeoutError("Himalayas request timed out") from None
        except httpx.HTTPStatusError as error:
            raise ProviderRequestError(
                f"Himalayas returned HTTP {error.response.status_code}"
            ) from None
        except httpx.RequestError:
            raise ProviderRequestError("Himalayas request failed") from None
        except ProviderResponseError:
            raise
        except ValueError:
            raise ProviderResponseError("Himalayas returned an invalid content length") from None


def _to_raw_job(job: _HimalayasJob) -> RawJob:
    countries = tuple(item.alpha2.upper() for item in job.location_restrictions)
    scope = RemoteEligibilityScope.RESTRICTED if countries else RemoteEligibilityScope.WORLDWIDE
    salary_is_annual = (job.salary_period or "annual").casefold() == "annual"
    salary_min = round(job.min_salary) if salary_is_annual and job.min_salary is not None else None
    salary_max = round(job.max_salary) if salary_is_annual and job.max_salary is not None else None
    currency = job.currency if salary_min is not None or salary_max is not None else None
    payload: dict[str, JsonValue] = {"attribution": "Himalayas"}
    if job.timezone_restrictions:
        payload["timezone_restrictions"] = list(job.timezone_restrictions)
    if job.categories:
        payload["categories"] = list(job.categories)
    if job.salary_period:
        payload["salary_period"] = job.salary_period
    return RawJob(
        provider=HIMALAYAS_PROVIDER_NAME,
        external_id=job.guid,
        external_id_is_stable=True,
        title=job.title,
        company_name=job.company_name,
        location=_remote_location(job.location_restrictions),
        remote_type=WorkArrangement.REMOTE,
        remote_eligibility_scope=scope,
        remote_eligible_countries=countries,
        description=job.description or job.excerpt or "Remote job listing",
        url=job.application_link,
        salary_min=salary_min,
        salary_max=salary_max,
        salary_currency=currency,
        employment_type=_employment_type(job.employment_type),
        posted_at=_timestamp(job.pub_date),
        payload=payload,
    )


def _remote_location(restrictions: tuple[_LocationRestriction, ...]) -> str:
    if not restrictions:
        return "Remote — Worldwide"
    names = tuple(item.name for item in restrictions)
    if len(names) <= 4:
        suffix = ", ".join(names)
    else:
        suffix = f"{', '.join(names[:3])} + {len(names) - 3} more countries"
    return f"Remote — {suffix}"


def _employment_type(value: str | None) -> EmploymentType | None:
    normalized = (value or "").casefold().replace("-", " ")
    mapping = {
        "full time": EmploymentType.FULL_TIME,
        "part time": EmploymentType.PART_TIME,
        "contractor": EmploymentType.CONTRACT,
        "contract": EmploymentType.CONTRACT,
        "temporary": EmploymentType.TEMPORARY,
        "intern": EmploymentType.INTERNSHIP,
        "internship": EmploymentType.INTERNSHIP,
    }
    return mapping.get(normalized)


def _timestamp(value: int | float | datetime) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    divisor = 1_000 if value > 100_000_000_000 else 1
    return datetime.fromtimestamp(value / divisor, tz=UTC)
