"""Adapter-specific Himalayas remote eligibility behavior."""

from uuid import UUID

import httpx
import pytest

from job_notifier.domain.enums import RemoteEligibilityScope, WorkArrangement
from job_notifier.domain.jobs import (
    JobSearchRequest,
    SearchQuery,
)
from job_notifier.search.providers.himalayas import HimalayasProvider


def _request() -> JobSearchRequest:
    return JobSearchRequest(
        user_id=UUID(int=1),
        search_run_id=UUID(int=2),
        query=SearchQuery(
            query_id=UUID(int=3),
            terms="Platform Engineer",
            target_title="Platform Engineer",
            rationale="Explicit desired role.",
        ),
        country="NG",
    )


@pytest.mark.asyncio
async def test_himalayas_maps_empty_location_restrictions_to_worldwide() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "title": "Platform Engineer",
                        "excerpt": "Build global infrastructure.",
                        "companyName": "Remote Corp",
                        "employmentType": "Full Time",
                        "minSalary": None,
                        "maxSalary": None,
                        "currency": "USD",
                        "locationRestrictions": [],
                        "timezoneRestrictions": [],
                        "categories": ["Engineering"],
                        "description": "Work remotely from anywhere.",
                        "pubDate": 1788080400000,
                        "applicationLink": "https://himalayas.app/jobs/global-1",
                        "guid": "global-1",
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        jobs = await HimalayasProvider(client=client).search(_request())

    assert requests[0].url.params["country"] == "NG"
    assert requests[0].url.params["exclude_worldwide"] == "false"
    assert jobs[0].remote_type is WorkArrangement.REMOTE
    assert jobs[0].remote_eligibility_scope is RemoteEligibilityScope.WORLDWIDE
    assert jobs[0].remote_eligible_countries == ()
    assert jobs[0].location == "Remote — Worldwide"
