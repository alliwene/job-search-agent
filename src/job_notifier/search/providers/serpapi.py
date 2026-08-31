"""SerpApi Google Jobs adapter for country-localized job discovery."""

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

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

SERPAPI_PROVIDER_NAME = "serpapi"
_DEFAULT_BASE_URL = "https://serpapi.com"
_RELATIVE_AGE = re.compile(
    r"^(?P<count>\d+)\+?\s+(?P<unit>minute|hour|day|week|month)s?\s+ago$",
    re.IGNORECASE,
)
_SENSITIVE_ERROR_VALUE = re.compile(
    r"\b(?P<name>api[_ -]?key|authorization|access[_ -]?token)"
    r"(?P<separator>\s*(?:=|:)\s*)(?P<value>[^&\s,;]+)",
    re.IGNORECASE,
)
_MAX_ERROR_DETAIL_LENGTH = 300

Clock = Callable[[], datetime]


class _SerpApiModel(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class _ApplyOption(_SerpApiModel):
    title: str | None = None
    link: str = Field(min_length=1)


class _DetectedExtensions(_SerpApiModel):
    posted_at: str | None = None
    schedule_type: str | None = None
    work_from_home: bool = False


class _SerpApiJob(_SerpApiModel):
    job_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    company_name: str = Field(min_length=1)
    location: str | None = None
    description: str | None = Field(default=None, min_length=1)
    via: str | None = None
    share_link: str | None = None
    apply_options: tuple[_ApplyOption, ...] = ()
    detected_extensions: _DetectedExtensions = Field(default_factory=_DetectedExtensions)


class _SerpApiSearchMetadata(_SerpApiModel):
    status: str | None = Field(default=None, min_length=1, max_length=50)


class _SerpApiSearchResponse(_SerpApiModel):
    search_metadata: _SerpApiSearchMetadata = Field(default_factory=_SerpApiSearchMetadata)
    jobs_results: tuple[JsonValue, ...] = ()
    error: str | None = None


def _api_error_message(*, error: str | None, status: str | None) -> str:
    message = "SerpApi returned an API error"
    if error:
        detail = " ".join(error.split())
        detail = _SENSITIVE_ERROR_VALUE.sub(
            lambda match: f"{match.group('name')}{match.group('separator')}[redacted]",
            detail,
        )
        if detail:
            return f"{message}: {detail[:_MAX_ERROR_DETAIL_LENGTH]}"
    if status:
        return f"{message} (status {status})"
    return message


class SerpApiProvider:
    """Translate SerpApi Google Jobs results into provider-neutral raw jobs."""

    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        api_key: str,
        default_country: str = "NG",
        default_location: str = "Nigeria",
        language: str = "en",
        request_timeout_seconds: float = 30.0,
        max_response_bytes: int = 5_000_000,
        base_url: str = _DEFAULT_BASE_URL,
        clock: Clock | None = None,
    ) -> None:
        if not api_key.strip():
            raise ProviderConfigurationError("SerpApi API key is required")
        if request_timeout_seconds <= 0:
            raise ProviderConfigurationError("SerpApi request timeout must be positive")
        if max_response_bytes < 1:
            raise ProviderConfigurationError("SerpApi response byte limit must be positive")
        country = default_country.strip().upper()
        if len(country) != 2 or not country.isalpha():
            raise ProviderConfigurationError("SerpApi country must be a two-letter code")
        if not default_location.strip():
            raise ProviderConfigurationError("SerpApi default location is required")
        if len(language.strip()) != 2 or not language.strip().isalpha():
            raise ProviderConfigurationError("SerpApi language must be a two-letter code")
        self._client = client
        self._api_key = api_key
        self._default_country = country
        self._default_location = default_location.strip()
        self._language = language.strip().casefold()
        self._request_timeout_seconds = request_timeout_seconds
        self._max_response_bytes = max_response_bytes
        self._base_url = base_url.rstrip("/")
        self._clock = clock or (lambda: datetime.now(UTC))

    @property
    def name(self) -> str:
        return SERPAPI_PROVIDER_NAME

    @trace_boundary(
        name="provider.serpapi",
        run_type="tool",
        process_inputs=safe_provider_search_inputs,
        process_outputs=safe_provider_search_output,
        process_error=safe_provider_search_error,
    )
    async def search(self, request: JobSearchRequest) -> tuple[RawJob, ...]:
        """Search localized Google Jobs results with one SerpApi credit."""
        country = request.country or self._default_country
        terms = request.query.terms
        if request.query.remote_only and "remote" not in terms.casefold():
            terms = f"{terms} remote"
        location = request.query.location
        if location is None or location.casefold() in {"remote", "worldwide"}:
            location = self._default_location if country == self._default_country else country
        parameters = {
            "engine": "google_jobs",
            "api_key": self._api_key,
            "q": terms,
            "location": location,
            "gl": country.casefold(),
            "hl": self._language,
        }
        body = await self._request(parameters)
        try:
            payload = _SerpApiSearchResponse.model_validate(json.loads(body))
            status = (
                payload.search_metadata.status.casefold()
                if payload.search_metadata.status is not None
                else None
            )
            if (status is not None and status != "success") or (payload.error and status is None):
                raise ProviderResponseError(
                    _api_error_message(
                        error=payload.error,
                        status=payload.search_metadata.status,
                    )
                )
            jobs: list[RawJob] = []
            for value in payload.jobs_results:
                if len(jobs) >= request.max_results:
                    break
                try:
                    job = _SerpApiJob.model_validate(value)
                    jobs.append(self._to_raw_job(job, country=country))
                except (TypeError, ValueError):
                    continue
            if payload.jobs_results and not jobs:
                raise ProviderResponseError(
                    "SerpApi returned jobs but none contained the required fields"
                )
            return tuple(jobs)
        except ProviderResponseError:
            raise
        except (TypeError, ValueError) as error:
            raise ProviderResponseError(
                "SerpApi returned an invalid job-search response"
            ) from error

    async def _request(self, parameters: dict[str, str]) -> bytes:
        try:
            async with self._client.stream(
                "GET",
                f"{self._base_url}/search.json",
                params=parameters,
                headers={"Accept": "application/json"},
                timeout=self._request_timeout_seconds,
            ) as response:
                response.raise_for_status()
                content_length = response.headers.get("content-length")
                if content_length and int(content_length) > self._max_response_bytes:
                    raise ProviderResponseError("SerpApi response exceeded the byte limit")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self._max_response_bytes:
                        raise ProviderResponseError("SerpApi response exceeded the byte limit")
                return bytes(body)
        except httpx.TimeoutException:
            raise ProviderTimeoutError("SerpApi request timed out") from None
        except httpx.HTTPStatusError as error:
            raise ProviderRequestError(
                f"SerpApi returned HTTP {error.response.status_code}"
            ) from None
        except httpx.RequestError:
            raise ProviderRequestError("SerpApi request failed") from None
        except ProviderResponseError:
            raise
        except ValueError:
            raise ProviderResponseError("SerpApi returned an invalid content length") from None

    def _to_raw_job(self, job: _SerpApiJob, *, country: str) -> RawJob:
        extensions = job.detected_extensions
        payload: dict[str, JsonValue] = {}
        if job.via:
            payload["publisher"] = job.via
        return RawJob(
            provider=SERPAPI_PROVIDER_NAME,
            external_id=job.job_id,
            external_id_is_stable=True,
            title=job.title,
            company_name=job.company_name,
            country=country,
            location=job.location,
            remote_type=(WorkArrangement.REMOTE if extensions.work_from_home else None),
            description=job.description or f"{job.title} at {job.company_name}",
            url=_job_url(job),
            employment_type=_employment_type(extensions.schedule_type),
            posted_at=_posted_at(extensions.posted_at, now=self._clock()),
            payload=payload,
        )


def _job_url(job: _SerpApiJob) -> str:
    if job.apply_options:
        return job.apply_options[0].link
    if job.share_link:
        return job.share_link
    raise ValueError("SerpApi job did not include an application URL")


def _employment_type(value: str | None) -> EmploymentType | None:
    normalized = (value or "").casefold().replace("-", " ")
    mapping = {
        "full time": EmploymentType.FULL_TIME,
        "part time": EmploymentType.PART_TIME,
        "contractor": EmploymentType.CONTRACT,
        "contract": EmploymentType.CONTRACT,
        "temporary": EmploymentType.TEMPORARY,
        "internship": EmploymentType.INTERNSHIP,
    }
    return mapping.get(normalized)


def _posted_at(value: str | None, *, now: datetime) -> datetime | None:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("SerpApi clock must return an aware datetime")
    normalized = (value or "").strip().casefold()
    if normalized in {"just posted", "today"}:
        return now
    match = _RELATIVE_AGE.fullmatch(normalized)
    if match is None:
        return None
    count = int(match.group("count"))
    unit = match.group("unit").casefold()
    if unit == "minute":
        delta = timedelta(minutes=count)
    elif unit == "hour":
        delta = timedelta(hours=count)
    elif unit == "day":
        delta = timedelta(days=count)
    elif unit == "week":
        delta = timedelta(weeks=count)
    else:
        delta = timedelta(days=count * 30)
    return now - delta
