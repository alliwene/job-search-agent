"""Jooble regional job-search API adapter."""

import json
import re
from datetime import datetime
from urllib.parse import quote, urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from job_notifier.domain.enums import EmploymentType, WorkArrangement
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

JOOBLE_PROVIDER_NAME = "jooble"
_DEFAULT_BASE_URL = "https://ng.jooble.org"
_GENERIC_LOCATIONS = frozenset({"anywhere", "remote", "worldwide"})
_ANNUAL_SALARY = re.compile(r"\b(?:annual(?:ly)?|per\s+annum|per\s+year)\b", re.IGNORECASE)
_CURRENCY_CODE = re.compile(r"\b([A-Z]{3})\b")
_SALARY_NUMBER = re.compile(r"\d{1,3}(?:[ ,]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_MAX_PAYLOAD_TEXT_LENGTH = 500
_SUPPORTED_CURRENCY_CODES = frozenset(
    {
        "AUD",
        "CAD",
        "CHF",
        "EUR",
        "GBP",
        "GHS",
        "KES",
        "NGN",
        "NZD",
        "PLN",
        "SGD",
        "USD",
        "ZAR",
    }
)


class _JoobleModel(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        str_strip_whitespace=True,
        populate_by_name=True,
    )


class _JoobleJob(_JoobleModel):
    id: str | int
    title: str = Field(min_length=1)
    location: str | None = None
    snippet: str | None = None
    salary: str | None = None
    source: str | None = None
    type: str | None = None
    link: str = Field(min_length=1)
    company: str = Field(min_length=1)
    updated: datetime | None = None


class _JoobleSearchResponse(_JoobleModel):
    total_count: int | None = Field(default=None, alias="totalCount", ge=0)
    jobs: tuple[JsonValue, ...]


class JoobleProvider:
    """Translate one regional Jooble API response into provider-neutral jobs."""

    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        api_key: str,
        default_country: str = "NG",
        default_location: str = "Nigeria",
        request_timeout_seconds: float = 30.0,
        max_response_bytes: int = 5_000_000,
        base_url: str = _DEFAULT_BASE_URL,
    ) -> None:
        if not api_key.strip():
            raise ProviderConfigurationError("Jooble API key is required")
        if request_timeout_seconds <= 0:
            raise ProviderConfigurationError("Jooble request timeout must be positive")
        if max_response_bytes < 1:
            raise ProviderConfigurationError("Jooble response byte limit must be positive")
        country = default_country.strip().upper()
        if len(country) != 2 or not country.isalpha():
            raise ProviderConfigurationError("Jooble country must be a two-letter code")
        location = default_location.strip()
        if not location:
            raise ProviderConfigurationError("Jooble default location is required")
        parsed_base_url = urlsplit(base_url)
        if (
            parsed_base_url.scheme not in {"http", "https"}
            or not parsed_base_url.hostname
            or parsed_base_url.username
            or parsed_base_url.password
            or parsed_base_url.query
            or parsed_base_url.fragment
        ):
            raise ProviderConfigurationError("Jooble base URL must be an absolute HTTP(S) URL")

        self._client = client
        self._api_key = api_key.strip()
        self._default_country = country
        self._default_location = location
        self._request_timeout_seconds = request_timeout_seconds
        self._max_response_bytes = max_response_bytes
        self._base_url = base_url.rstrip("/")

    @property
    def name(self) -> str:
        return JOOBLE_PROVIDER_NAME

    @trace_boundary(
        name="provider.jooble",
        run_type="tool",
        process_inputs=safe_provider_search_inputs,
        process_outputs=safe_provider_search_output,
        process_error=safe_provider_search_error,
    )
    async def search(self, request: JobSearchRequest) -> tuple[RawJob, ...]:
        """Search the configured Jooble market, spending at most one API request."""
        country = (request.country or self._default_country).upper()
        if country != self._default_country:
            return ()

        location = request.query.location
        if location is None or location.casefold() in _GENERIC_LOCATIONS:
            location = self._default_location
        request_payload: dict[str, str | int | bool] = {
            "keywords": request.query.target_title,
            "location": location,
            "page": 1,
            "ResultOnPage": request.max_results,
            "companysearch": False,
        }
        body = await self._request(request_payload)

        try:
            payload = _JoobleSearchResponse.model_validate(json.loads(body))
            jobs: list[RawJob] = []
            for value in payload.jobs:
                if len(jobs) >= request.max_results:
                    break
                try:
                    job = _JoobleJob.model_validate(value)
                    jobs.append(self._to_raw_job(job, country=country))
                except (TypeError, ValueError):
                    continue
            if payload.jobs and not jobs:
                raise ProviderResponseError(
                    "Jooble returned jobs but none contained the required fields"
                )
            return tuple(jobs)
        except ProviderResponseError:
            raise
        except (TypeError, ValueError) as error:
            raise ProviderResponseError("Jooble returned an invalid job-search response") from error

    async def _request(self, payload: dict[str, str | int | bool]) -> bytes:
        endpoint = f"{self._base_url}/api/{quote(self._api_key, safe='')}"
        try:
            async with self._client.stream(
                "POST",
                endpoint,
                json=payload,
                headers={"Accept": "application/json", "Content-Type": "application/json"},
                timeout=self._request_timeout_seconds,
            ) as response:
                response.raise_for_status()
                content_length = response.headers.get("content-length")
                if content_length and int(content_length) > self._max_response_bytes:
                    raise ProviderResponseError("Jooble response exceeded the byte limit")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self._max_response_bytes:
                        raise ProviderResponseError("Jooble response exceeded the byte limit")
                return bytes(body)
        except httpx.TimeoutException:
            raise ProviderTimeoutError("Jooble request timed out") from None
        except httpx.HTTPStatusError as error:
            raise ProviderRequestError(
                f"Jooble returned HTTP {error.response.status_code}"
            ) from None
        except httpx.RequestError:
            raise ProviderRequestError("Jooble request failed") from None
        except ProviderResponseError:
            raise
        except ValueError:
            raise ProviderResponseError("Jooble returned an invalid content length") from None

    @staticmethod
    def _to_raw_job(job: _JoobleJob, *, country: str) -> RawJob:
        salary_min, salary_max, salary_currency = _parse_annual_salary(job.salary)
        payload: dict[str, JsonValue] = {"attribution": "Jooble"}
        if job.source:
            payload["publisher"] = job.source[:_MAX_PAYLOAD_TEXT_LENGTH]
        if job.salary:
            payload["salary_text"] = job.salary[:_MAX_PAYLOAD_TEXT_LENGTH]
        remote_type = (
            WorkArrangement.REMOTE if job.location and "remote" in job.location.casefold() else None
        )
        return RawJob(
            provider=JOOBLE_PROVIDER_NAME,
            external_id=str(job.id),
            external_id_is_stable=True,
            title=job.title,
            company_name=job.company,
            country=country,
            location=job.location,
            remote_type=remote_type,
            description=job.snippet or f"{job.title} at {job.company}",
            url=job.link,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=salary_currency,
            employment_type=_employment_type(job.type),
            posted_at=job.updated,
            payload=payload,
        )


def _parse_annual_salary(value: str | None) -> tuple[int | None, int | None, str | None]:
    if not value or not _ANNUAL_SALARY.search(value):
        return None, None, None
    currency = next(
        (
            match.group(1)
            for match in _CURRENCY_CODE.finditer(value.upper())
            if match.group(1) in _SUPPORTED_CURRENCY_CODES
        ),
        None,
    )
    if currency is None:
        return None, None, None
    amounts = [
        round(float(match.group().replace(",", "").replace(" ", "")))
        for match in _SALARY_NUMBER.finditer(value)
    ]
    if not amounts:
        return None, None, None
    salary_min = amounts[0]
    salary_max = amounts[1] if len(amounts) > 1 else None
    if salary_max is not None and salary_max < salary_min:
        salary_min, salary_max = salary_max, salary_min
    return salary_min, salary_max, currency


def _employment_type(value: str | None) -> EmploymentType | None:
    normalized = re.sub(r"[\s-]+", "_", (value or "").strip().casefold())
    mapping = {
        "full_time": EmploymentType.FULL_TIME,
        "part_time": EmploymentType.PART_TIME,
        "contract": EmploymentType.CONTRACT,
        "contractor": EmploymentType.CONTRACT,
        "temporary": EmploymentType.TEMPORARY,
        "internship": EmploymentType.INTERNSHIP,
    }
    return mapping.get(normalized)


__all__ = ["JOOBLE_PROVIDER_NAME", "JoobleProvider"]
