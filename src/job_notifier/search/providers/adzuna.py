"""Adzuna job-search API adapter."""

import json
from datetime import datetime

import httpx
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from job_notifier.domain.enums import EmploymentType
from job_notifier.domain.models import JobSearchRequest, RawJob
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

ADZUNA_PROVIDER_NAME = "adzuna"
_DEFAULT_BASE_URL = "https://api.adzuna.com"
_COUNTRY_CURRENCIES = {
    "at": "EUR",
    "au": "AUD",
    "be": "EUR",
    "br": "BRL",
    "ca": "CAD",
    "ch": "CHF",
    "de": "EUR",
    "fr": "EUR",
    "gb": "GBP",
    "in": "INR",
    "it": "EUR",
    "nl": "EUR",
    "nz": "NZD",
    "pl": "PLN",
    "sg": "SGD",
    "us": "USD",
    "za": "ZAR",
}


class _AdzunaModel(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class _AdzunaCompany(_AdzunaModel):
    display_name: str = Field(min_length=1)


class _AdzunaLocation(_AdzunaModel):
    display_name: str | None = None
    area: tuple[str, ...] = ()


class _AdzunaCategory(_AdzunaModel):
    label: str | None = None
    tag: str | None = None


class _AdzunaJob(_AdzunaModel):
    id: str | int
    title: str = Field(min_length=1)
    company: _AdzunaCompany
    location: _AdzunaLocation | None = None
    description: str = Field(min_length=1)
    redirect_url: str = Field(min_length=1)
    created: datetime | None = None
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    contract_time: str | None = None
    contract_type: str | None = None
    category: _AdzunaCategory | None = None


class _AdzunaSearchResponse(_AdzunaModel):
    results: tuple[_AdzunaJob, ...]


class AdzunaProvider:
    """Translate the official Adzuna search endpoint into provider-neutral raw jobs."""

    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        app_id: str,
        app_key: str,
        default_country: str = "GB",
        request_timeout_seconds: float = 30.0,
        max_response_bytes: int = 5_000_000,
        base_url: str = _DEFAULT_BASE_URL,
    ) -> None:
        if not app_id.strip() or not app_key.strip():
            raise ProviderConfigurationError("Adzuna app ID and app key are required")
        if request_timeout_seconds <= 0:
            raise ProviderConfigurationError("Adzuna request timeout must be positive")
        if max_response_bytes < 1:
            raise ProviderConfigurationError("Adzuna response byte limit must be positive")
        normalized_country = default_country.strip().casefold()
        if len(normalized_country) != 2 or not normalized_country.isalpha():
            raise ProviderConfigurationError("Adzuna country must be a two-letter code")
        self._client = client
        self._app_id = app_id
        self._app_key = app_key
        self._default_country = normalized_country
        self._request_timeout_seconds = request_timeout_seconds
        self._max_response_bytes = max_response_bytes
        self._base_url = base_url.rstrip("/")

    @property
    def name(self) -> str:
        return ADZUNA_PROVIDER_NAME

    @trace_boundary(
        name="provider.adzuna",
        run_type="tool",
        process_inputs=safe_provider_search_inputs,
        process_outputs=safe_provider_search_output,
        process_error=safe_provider_search_error,
    )
    async def search(self, request: JobSearchRequest) -> tuple[RawJob, ...]:
        """Search Adzuna and validate every result before it leaves the adapter."""
        country = (request.country or self._default_country).casefold()
        endpoint = f"{self._base_url}/v1/api/jobs/{country}/search/1"
        terms = request.query.terms
        if request.query.remote_only and "remote" not in terms.casefold():
            terms = f"{terms} remote"
        parameters: dict[str, str | int] = {
            "app_id": self._app_id,
            "app_key": self._app_key,
            "content-type": "application/json",
            "results_per_page": request.max_results,
            "what": terms,
        }
        if request.query.location:
            parameters["where"] = request.query.location

        try:
            async with self._client.stream(
                "GET",
                endpoint,
                params=parameters,
                headers={"Accept": "application/json"},
                timeout=self._request_timeout_seconds,
            ) as response:
                response.raise_for_status()
                content_length = response.headers.get("content-length")
                if content_length and int(content_length) > self._max_response_bytes:
                    raise ProviderResponseError("Adzuna response exceeded the byte limit")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self._max_response_bytes:
                        raise ProviderResponseError("Adzuna response exceeded the byte limit")
        except httpx.TimeoutException:
            raise ProviderTimeoutError("Adzuna request timed out") from None
        except httpx.HTTPStatusError as error:
            raise ProviderRequestError(
                f"Adzuna returned HTTP {error.response.status_code}"
            ) from None
        except httpx.RequestError:
            raise ProviderRequestError("Adzuna request failed") from None
        except ProviderResponseError:
            raise
        except ValueError:
            raise ProviderResponseError("Adzuna returned an invalid content length") from None

        try:
            payload = _AdzunaSearchResponse.model_validate(json.loads(body))
            return tuple(
                self._to_raw_job(job, country=country)
                for job in payload.results[: request.max_results]
            )
        except (TypeError, ValueError) as error:
            raise ProviderResponseError("Adzuna returned an invalid job-search response") from error

    @staticmethod
    def _to_raw_job(job: _AdzunaJob, *, country: str) -> RawJob:
        salary_currency = _COUNTRY_CURRENCIES.get(country)
        salary_min = (
            round(job.salary_min) if salary_currency and job.salary_min is not None else None
        )
        salary_max = (
            round(job.salary_max) if salary_currency and job.salary_max is not None else None
        )
        location = job.location.display_name if job.location else None
        payload: dict[str, JsonValue] = {}
        if job.category:
            if job.category.label:
                payload["category_label"] = job.category.label
            if job.category.tag:
                payload["category_tag"] = job.category.tag
        if job.location and job.location.area:
            payload["location_area"] = list(job.location.area)
        return RawJob(
            provider=ADZUNA_PROVIDER_NAME,
            external_id=str(job.id),
            external_id_is_stable=True,
            title=job.title,
            company_name=job.company.display_name,
            country=country,
            location=location,
            description=job.description,
            url=job.redirect_url,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=(
                salary_currency if salary_min is not None or salary_max is not None else None
            ),
            employment_type=_employment_type(job),
            posted_at=job.created,
            payload=payload,
        )


def _employment_type(job: _AdzunaJob) -> EmploymentType | None:
    contract_type = (job.contract_type or "").casefold()
    contract_time = (job.contract_time or "").casefold()
    if contract_type == "contract":
        return EmploymentType.CONTRACT
    if contract_type == "temporary":
        return EmploymentType.TEMPORARY
    if contract_time == "part_time":
        return EmploymentType.PART_TIME
    if contract_time == "full_time":
        return EmploymentType.FULL_TIME
    return None
