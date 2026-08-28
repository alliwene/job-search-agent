"""Tests for bounded and SSRF-aware website profile ingestion."""

from collections.abc import Sequence

import httpx
import pytest

from job_notifier.personalization.exceptions import WebsiteFetchError
from job_notifier.personalization.website_parser import WebsiteParser


async def _public_resolver(host: str, port: int) -> Sequence[str]:
    del host, port
    return ("93.184.216.34",)


async def _no_sleep(delay: float) -> None:
    del delay


def _parser(
    handler: httpx.MockTransport,
    *,
    max_bytes: int = 10_000,
    retry_attempts: int = 1,
) -> WebsiteParser:
    return WebsiteParser(
        client=httpx.AsyncClient(transport=handler, follow_redirects=False),
        max_bytes=max_bytes,
        max_characters=10_000,
        max_redirects=2,
        retry_attempts=retry_attempts,
        address_resolver=_public_resolver,
        sleep=_no_sleep,
    )


@pytest.mark.asyncio
async def test_website_parser_follows_checked_redirects_and_removes_page_chrome() -> None:
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        if request.url.path == "/start":
            return httpx.Response(302, headers={"Location": "/about"})
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html; charset=utf-8"},
            text="""
                <html><nav>Navigation</nav><main>
                <h1>Applied AI Engineer</h1>
                <p>Builds reliable Python systems.</p>
                <script>ignore()</script></main><footer>Copyright</footer></html>
            """,
        )

    parser = _parser(httpx.MockTransport(handler))

    document = await parser.parse("https://profile.example/start#bio")

    assert requested_urls == [
        "https://profile.example/start",
        "https://profile.example/about",
    ]
    assert document.source_url == "https://profile.example/start"
    assert document.final_url == "https://profile.example/about"
    assert "Applied AI Engineer" in document.text
    assert "Navigation" not in document.text
    assert "Copyright" not in document.text
    assert "ignore" not in document.text
    assert "Applied AI" not in repr(document)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/profile",
        "http://127.0.0.1/profile",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.1/profile",
    ],
)
async def test_website_parser_blocks_non_public_targets(url: str) -> None:
    requests = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(200, text="Should not be fetched")

    parser = _parser(httpx.MockTransport(handler))

    with pytest.raises(WebsiteFetchError, match="public address"):
        await parser.parse(url)

    assert requests == 0


@pytest.mark.asyncio
async def test_website_parser_enforces_streamed_response_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            headers={"Content-Type": "text/plain"},
            content=b"too large",
        )

    parser = _parser(httpx.MockTransport(handler), max_bytes=3)

    with pytest.raises(WebsiteFetchError, match="byte limit"):
        await parser.parse("https://profile.example")


@pytest.mark.asyncio
async def test_website_parser_retries_only_transient_statuses() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        del request
        attempts += 1
        status = 503 if attempts == 1 else 200
        return httpx.Response(
            status,
            headers={"Content-Type": "text/plain"},
            text="Profile text",
        )

    parser = _parser(httpx.MockTransport(handler), retry_attempts=2)

    document = await parser.parse("https://profile.example")

    assert document.text == "Profile text"
    assert attempts == 2
