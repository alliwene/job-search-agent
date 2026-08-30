"""Bounded, SSRF-aware personal-website fetching and relevant-text extraction."""

import asyncio
import ipaddress
import re
import socket
import unicodedata
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Protocol
from urllib.parse import urljoin

import httpx

from job_notifier.observability.decorators import trace_boundary
from job_notifier.observability.privacy import (
    safe_website_fetch_error,
    safe_website_fetch_inputs,
    safe_website_fetch_output,
)
from job_notifier.personalization.exceptions import WebsiteFetchError
from job_notifier.personalization.hashing import hash_bytes
from job_notifier.personalization.resume_parser import clean_profile_text

WEBSITE_PARSER_VERSION = "website_html_v1"
_ALLOWED_CONTENT_TYPES = {"application/xhtml+xml", "text/html", "text/plain"}
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_SUPPRESSED_ELEMENTS = {
    "aside",
    "canvas",
    "footer",
    "form",
    "header",
    "nav",
    "noscript",
    "script",
    "style",
    "svg",
    "template",
}
_BLOCK_ELEMENTS = {
    "article",
    "br",
    "div",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "main",
    "p",
    "section",
    "td",
    "th",
    "tr",
}
_CHARSET = re.compile(r"charset\s*=\s*[\"']?([^;\s\"']+)", re.IGNORECASE)

AddressResolver = Callable[[str, int], Awaitable[Sequence[str]]]
Sleep = Callable[[float], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class ParsedWebsite:
    """Clean website text and reproducibility metadata."""

    source_url: str
    final_url: str
    text: str = field(repr=False)
    content_hash: str
    fetched_at: datetime
    http_status: int
    parser_version: str = WEBSITE_PARSER_VERSION


class WebsiteProfileParser(Protocol):
    """Provider-neutral boundary for obtaining normalized website profile text."""

    async def parse(self, url: str) -> ParsedWebsite:
        """Return a normalized website document for extraction."""
        ...


@dataclass(frozen=True, slots=True)
class _FetchedResponse:
    status_code: int
    headers: httpx.Headers
    content: bytes


class _TransientWebsiteError(Exception):
    """Internal marker for network/status failures that are safe to retry."""


class _RelevantTextParser(HTMLParser):
    """Collect visible content while removing common repeated page chrome."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._suppressed_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        normalized = tag.casefold()
        if normalized in _SUPPRESSED_ELEMENTS:
            self._suppressed_depth += 1
        elif self._suppressed_depth == 0 and normalized in _BLOCK_ELEMENTS:
            self._parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if self._suppressed_depth == 0 and tag.casefold() in _BLOCK_ELEMENTS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        normalized = tag.casefold()
        if normalized in _SUPPRESSED_ELEMENTS:
            if self._suppressed_depth > 0:
                self._suppressed_depth -= 1
        elif self._suppressed_depth == 0 and normalized in _BLOCK_ELEMENTS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._suppressed_depth == 0:
            self._parts.append(data)

    def text(self) -> str:
        return clean_profile_text(" ".join(self._parts))


class WebsiteParser:
    """Fetch one website with explicit limits, redirects, retries, and address checks."""

    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        max_bytes: int,
        max_characters: int,
        max_redirects: int,
        retry_attempts: int,
        address_resolver: AddressResolver | None = None,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._client = client
        self._max_bytes = max_bytes
        self._max_characters = max_characters
        self._max_redirects = max_redirects
        self._retry_attempts = retry_attempts
        self._address_resolver = address_resolver or resolve_host_addresses
        self._sleep = sleep

    @trace_boundary(
        name="website.fetch",
        run_type="tool",
        process_inputs=safe_website_fetch_inputs,
        process_outputs=safe_website_fetch_output,
        process_error=safe_website_fetch_error,
    )
    async def parse(self, url: str) -> ParsedWebsite:
        """Fetch and convert a public HTTP(S) profile page into bounded clean text."""
        source_url = canonicalize_profile_url(url)
        current_url = source_url

        for redirect_count in range(self._max_redirects + 1):
            await self._validate_public_url(current_url)
            response = await self._fetch_with_retries(current_url)
            if response.status_code in _REDIRECT_STATUSES:
                if redirect_count >= self._max_redirects:
                    raise WebsiteFetchError("website exceeded the configured redirect limit")
                location = response.headers.get("location")
                if not location:
                    raise WebsiteFetchError("website redirect did not include a location")
                current_url = canonicalize_profile_url(urljoin(current_url, location))
                continue

            if not 200 <= response.status_code < 300:
                raise WebsiteFetchError(f"website returned HTTP {response.status_code}")

            media_type = response.headers.get("content-type", "").partition(";")[0].casefold()
            if media_type not in _ALLOWED_CONTENT_TYPES:
                raise WebsiteFetchError("website response must be HTML or plain text")

            decoded = _decode_content(response.content, response.headers.get("content-type", ""))
            if media_type == "text/plain":
                text = clean_profile_text(decoded)
            else:
                parser = _RelevantTextParser()
                try:
                    parser.feed(decoded)
                    parser.close()
                except Exception as error:
                    raise WebsiteFetchError("website HTML could not be parsed") from error
                text = parser.text()

            if not text:
                raise WebsiteFetchError("website contains no extractable profile text")
            if len(text) > self._max_characters:
                raise WebsiteFetchError(
                    "website profile text exceeds the configured character limit"
                )

            return ParsedWebsite(
                source_url=source_url,
                final_url=current_url,
                text=text,
                content_hash=hash_bytes(response.content),
                fetched_at=datetime.now(UTC),
                http_status=response.status_code,
            )

        raise WebsiteFetchError("website redirect handling failed")

    async def _fetch_with_retries(self, url: str) -> _FetchedResponse:
        last_error: Exception | None = None
        for attempt in range(self._retry_attempts):
            try:
                response = await self._fetch_once(url)
                if response.status_code == 429 or response.status_code >= 500:
                    raise _TransientWebsiteError(f"transient website HTTP {response.status_code}")
                return response
            except (httpx.TimeoutException, httpx.NetworkError, _TransientWebsiteError) as error:
                last_error = error
                if attempt + 1 >= self._retry_attempts:
                    break
                await self._sleep(min(2**attempt, 4))
        raise WebsiteFetchError("website request failed after bounded retries") from last_error

    async def _fetch_once(self, url: str) -> _FetchedResponse:
        request = self._client.build_request("GET", url)
        response: httpx.Response | None = None
        try:
            response = await self._client.send(request, stream=True)
            if response.status_code in _REDIRECT_STATUSES or response.status_code >= 400:
                return _FetchedResponse(
                    status_code=response.status_code,
                    headers=response.headers,
                    content=b"",
                )

            content_length = response.headers.get("content-length")
            if content_length and int(content_length) > self._max_bytes:
                raise WebsiteFetchError("website response exceeds the configured byte limit")

            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > self._max_bytes:
                    raise WebsiteFetchError("website response exceeds the configured byte limit")
            return _FetchedResponse(
                status_code=response.status_code,
                headers=response.headers,
                content=bytes(body),
            )
        except ValueError as error:
            raise WebsiteFetchError("website returned an invalid content length") from error
        finally:
            if response is not None:
                await response.aclose()

    async def _validate_public_url(self, url: str) -> None:
        parsed = httpx.URL(url)
        host = parsed.host
        if host is None:
            raise WebsiteFetchError("website URL must include a hostname")
        if host.casefold() == "localhost" or host.casefold().endswith(".localhost"):
            raise WebsiteFetchError("website URL must resolve to a public address")

        try:
            literal_address = ipaddress.ip_address(host)
        except ValueError:
            addresses = await self._address_resolver(
                host, parsed.port or _default_port(parsed.scheme)
            )
            if not addresses:
                raise WebsiteFetchError("website hostname did not resolve") from None
            parsed_addresses = tuple(ipaddress.ip_address(address) for address in addresses)
        else:
            parsed_addresses = (literal_address,)

        if any(not address.is_global for address in parsed_addresses):
            raise WebsiteFetchError("website URL must resolve only to public addresses")


def canonicalize_profile_url(url: str) -> str:
    """Return a stable HTTP(S) source-slot URL without credentials or fragments."""
    try:
        parsed = httpx.URL(url.strip())
    except (TypeError, ValueError) as error:
        raise WebsiteFetchError("website URL is invalid") from error
    if parsed.scheme not in {"http", "https"} or parsed.host is None:
        raise WebsiteFetchError("website URL must be an absolute HTTP(S) URL")
    if parsed.username or parsed.password:
        raise WebsiteFetchError("website URL must not contain credentials")
    return str(parsed.copy_with(fragment=None))


async def resolve_host_addresses(host: str, port: int) -> Sequence[str]:
    """Resolve all current addresses for URL safety checks without blocking the event loop."""
    try:
        records = await asyncio.to_thread(
            socket.getaddrinfo,
            host,
            port,
            family=socket.AF_UNSPEC,
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as error:
        raise WebsiteFetchError("website hostname could not be resolved") from error
    return tuple(dict.fromkeys(str(record[4][0]) for record in records))


def _decode_content(content: bytes, content_type: str) -> str:
    match = _CHARSET.search(content_type)
    encoding = match.group(1) if match else "utf-8"
    try:
        return unicodedata.normalize("NFKC", content.decode(encoding))
    except (LookupError, UnicodeDecodeError) as error:
        raise WebsiteFetchError("website response uses an unsupported text encoding") from error


def _default_port(scheme: str) -> int:
    return 443 if scheme == "https" else 80
