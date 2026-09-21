"""Authenticated API identity, permission, ownership, and service-principal tests."""

from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from job_notifier.api.app import create_app
from job_notifier.api.runtime import ApiRuntime
from job_notifier.api.use_cases import ApiUseCases
from job_notifier.application import (
    CreateSchedule,
    CreateUser,
    DeleteSchedule,
    DispatchDue,
    GetJob,
    GetMe,
    GetPreferences,
    GetProfile,
    GetRun,
    ListJobs,
    ListRuns,
    ListSchedules,
    Liveness,
    Metrics,
    PatchPreferences,
    PutPreferences,
    RunSearch,
    UpdateSchedule,
    UpdateUser,
    UploadResume,
    UploadWebsites,
)
from job_notifier.application import (
    Readiness as ReadinessUseCase,
)
from job_notifier.auth.service import IdentityService
from job_notifier.auth.verifier import Auth0AccessTokenVerifier, JwksKeyResolver
from job_notifier.config import AuthSettings, Environment, Settings
from job_notifier.domain.jobs import SearchPreferences
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.domain.runs import SearchRun
from job_notifier.exceptions import ConfigurationError
from job_notifier.observability.operations import Readiness
from job_notifier.persistence.orm import Base, CandidateProfileRow, CandidateProfileVersionRow
from job_notifier.persistence.unit_of_work import SqlAlchemyUnitOfWork
from job_notifier.personalization.exceptions import ProfileExtractionError
from job_notifier.personalization.models import PersonalizationRequest, PersonalizationResult
from job_notifier.personalization.service import PersonalizationService
from job_notifier.scheduling.models import DispatchBatchResult, RunDispatchResult, ScheduleCreate
from job_notifier.scheduling.service import ScheduleService

_ISSUER = "https://tenant.example.test/"
_AUDIENCE = "https://api.job-notifier.example"
_JWKS_URL = f"{_ISSUER}.well-known/jwks.json"
_KEY_PATH = Path(__file__).parents[1] / "fixtures" / "auth_test_private_key.pem"
_NOW = datetime(2026, 8, 30, 7, 0, tzinfo=UTC)


def _private_key() -> RSAPrivateKey:
    key = serialization.load_pem_private_key(_KEY_PATH.read_bytes(), password=None)
    assert isinstance(key, RSAPrivateKey)
    return key


def _jwk() -> dict[str, object]:
    document = RSAAlgorithm.to_jwk(_private_key().public_key(), as_dict=True)
    document.update({"kid": "api-key", "alg": "RS256", "use": "sig"})
    return dict(document)


def _token(
    *,
    subject: str,
    permissions: tuple[str, ...] = (),
    service: bool = False,
) -> str:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "iss": _ISSUER,
        "sub": subject,
        "aud": _AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "permissions": list(permissions),
    }
    if service:
        claims["gty"] = "client-credentials"
    return jwt.encode(
        claims,
        _private_key(),
        algorithm="RS256",
        headers={"kid": "api-key"},
    )


class _ManualRunner:
    def __init__(self) -> None:
        self.user_ids: list[UUID] = []

    async def run_now(self, *, user_id: UUID) -> RunDispatchResult:
        self.user_ids.append(user_id)
        return RunDispatchResult(search_run_id=UUID(int=700), state={"status": "success"})


class _Dispatcher:
    def __init__(self) -> None:
        self.calls = 0

    async def dispatch_due(self) -> DispatchBatchResult:
        self.calls += 1
        return DispatchBatchResult(started_at=_NOW, completed_at=_NOW, outcomes=())


class _Health:
    async def readiness(self) -> Readiness:
        return Readiness(ready=True, database=True, migrations=True)


class _Metrics:
    async def render(self) -> str:
        return "job_notifier_search_runs_day 1\n"


class _Personalizer:
    def __init__(self) -> None:
        self.requests: list[PersonalizationRequest] = []

    async def personalize(self, request: PersonalizationRequest) -> PersonalizationResult:
        self.requests.append(request)
        return PersonalizationResult(
            profile=CandidateProfile(
                profile_id=UUID(int=800),
                user_id=request.user_id,
                version=1,
                skills=("Python",),
            ),
            search_preferences=SearchPreferences(),
            processed_source_ids=(UUID(int=801),),
            reused_source_ids=(),
            profile_version_created=True,
        )


class _GetRun:
    def __init__(self, run: SearchRun) -> None:
        self.run = run

    async def execute(self, *, principal: object, run_id: UUID) -> SearchRun:
        del principal
        assert run_id == self.run.id
        return self.run


class _ListRuns:
    def __init__(self, run: SearchRun) -> None:
        self.run = run

    async def execute(self, *, principal: object, limit: int) -> list[SearchRun]:
        del principal
        assert limit == 25
        return [self.run]


@asynccontextmanager
async def _personalization_context(personalizer: _Personalizer) -> Any:
    yield cast(PersonalizationService, personalizer)


@asynccontextmanager
async def _misconfigured_personalization_context() -> Any:
    raise ConfigurationError("PROFILE_EXTRACTION_MODEL is required")
    yield  # pragma: no cover


@asynccontextmanager
async def _invalid_structured_output_context() -> Any:
    raise ProfileExtractionError(
        "website profile extraction failed",
        error_code="structured_output_invalid",
        error_origin="llm_response_parsing",
        detail="LLM response did not match the required website profile schema",
        model_name="openai/gpt-5.4-nano",
        retryable=False,
        cause_type="ValueError",
        http_status_code=502,
    )
    yield  # pragma: no cover


@dataclass(slots=True)
class _ApiTestContext:
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    client: httpx.AsyncClient
    jwks_client: httpx.AsyncClient
    schedules: ScheduleService
    manual_runs: _ManualRunner
    dispatcher: _Dispatcher
    personalizer: _Personalizer
    runtime: ApiRuntime

    async def close(self) -> None:
        await self.client.aclose()
        await self.jwks_client.aclose()
        await self.engine.dispose()


async def _api_context(
    *,
    auto_provision: bool = True,
    raise_app_exceptions: bool = True,
) -> _ApiTestContext:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(dbapi_connection: Any, connection_record: Any) -> None:
        del connection_record
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        auth=AuthSettings(
            _env_file=None,
            required=True,
            issuer=_ISSUER,
            audience=_AUDIENCE,
            jwks_url=_JWKS_URL,
            auto_provision_users=auto_provision,
        ),
    )
    jwks_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"keys": [_jwk()]}))
    )
    verifier = Auth0AccessTokenVerifier(
        settings=settings.auth,
        keys=JwksKeyResolver(
            client=jwks_client,
            jwks_url=_JWKS_URL,
            algorithm="RS256",
            ttl_seconds=300,
            max_keys=5,
        ),
    )

    def unit_of_work_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(session_factory)

    schedules = ScheduleService(
        unit_of_work_factory=unit_of_work_factory,
        clock=lambda: _NOW,
    )
    manual_runs = _ManualRunner()
    dispatcher = _Dispatcher()
    personalizer = _Personalizer()
    identities = IdentityService(
        unit_of_work_factory=unit_of_work_factory,
        provider="auth0",
        auto_provision_users=auto_provision,
        clock=lambda: _NOW,
    )

    def personalization_factory():
        return _personalization_context(personalizer)

    runtime = ApiRuntime(
        verifier=verifier,
        identities=identities,
        use_cases=ApiUseCases(
            create_user=CreateUser(identities, settings.auth.issuer),
            get_me=GetMe(unit_of_work_factory),
            update_user=UpdateUser(unit_of_work_factory),
            get_profile=GetProfile(unit_of_work_factory),
            upload_resume=UploadResume(
                personalization_factory,
                settings.personalization.max_resume_bytes,
            ),
            upload_websites=UploadWebsites(personalization_factory),
            get_preferences=GetPreferences(unit_of_work_factory),
            put_preferences=PutPreferences(unit_of_work_factory),
            patch_preferences=PatchPreferences(unit_of_work_factory),
            get_run=GetRun(unit_of_work_factory),
            list_runs=ListRuns(unit_of_work_factory),
            run_search=RunSearch(manual_runs),
            dispatch_due=DispatchDue(dispatcher),
            get_job=GetJob(unit_of_work_factory),
            list_jobs=ListJobs(unit_of_work_factory),
            create_schedule=CreateSchedule(schedules),
            list_schedules=ListSchedules(schedules),
            update_schedule=UpdateSchedule(schedules),
            delete_schedule=DeleteSchedule(schedules),
            liveness=Liveness(),
            readiness=ReadinessUseCase(None),
            metrics=Metrics(enabled=False, api_key=None, reader=None),
        ),
    )
    app = create_app(settings=settings, runtime=runtime)
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=app,
            raise_app_exceptions=raise_app_exceptions,
        ),
        base_url="http://api.example.test",
    )
    return _ApiTestContext(
        engine=engine,
        session_factory=session_factory,
        client=client,
        jwks_client=jwks_client,
        schedules=schedules,
        manual_runs=manual_runs,
        dispatcher=dispatcher,
        personalizer=personalizer,
        runtime=runtime,
    )


def _authorization(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_me_fails_closed_and_maps_subject_to_one_internal_user() -> None:
    context = await _api_context()
    try:
        missing = await context.client.get("/me")
        token = _token(subject="auth0|one", permissions=("profile:read",))
        first = await context.client.get("/me", headers=_authorization(token))
        second = await context.client.get("/me", headers=_authorization(token))
    finally:
        await context.close()

    assert missing.status_code == 401
    assert missing.headers["www-authenticate"] == "Bearer"
    assert first.status_code == 200
    assert first.json()["user_id"] == second.json()["user_id"]
    assert first.json()["permissions"] == ["profile:read"]


@pytest.mark.asyncio
async def test_operational_endpoints_are_public_or_use_a_dedicated_secret() -> None:
    context = await _api_context()
    context.runtime.use_cases.readiness = ReadinessUseCase(_Health())
    context.runtime.use_cases.metrics = Metrics(
        enabled=True,
        api_key="metrics-secret",
        reader=_Metrics(),
    )
    try:
        live = await context.client.get("/health/live")
        ready = await context.client.get("/health/ready")
        missing = await context.client.get("/metrics")
        authorized = await context.client.get(
            "/metrics",
            headers={"Authorization": "Bearer metrics-secret"},
        )
    finally:
        await context.close()

    assert live.json() == {"status": "alive"}
    assert ready.json() == {"status": "ready", "database": True, "migrations": True}
    assert missing.status_code == 401
    assert authorized.status_code == 200
    assert authorized.text == "job_notifier_search_runs_day 1\n"


@pytest.mark.asyncio
async def test_uninvited_and_inactive_users_are_denied() -> None:
    invite_only = await _api_context(auto_provision=False)
    try:
        denied = await invite_only.client.get(
            "/me",
            headers=_authorization(_token(subject="auth0|not-invited")),
        )
    finally:
        await invite_only.close()
    assert denied.status_code == 403

    context = await _api_context()
    token = _token(subject="auth0|inactive")
    try:
        initial = await context.client.get("/me", headers=_authorization(token))
        user_id = UUID(initial.json()["user_id"])
        await context.runtime.use_cases.update_user.execute(
            principal=object(),
            user_id=user_id,
            is_active=False,
        )
        inactive = await context.client.get("/me", headers=_authorization(token))
    finally:
        await context.close()
    assert inactive.status_code == 403


@pytest.mark.asyncio
async def test_permissions_and_owner_scoping_deny_cross_user_schedule_updates() -> None:
    context = await _api_context()
    owner_token = _token(subject="auth0|owner", permissions=("schedules:write",))
    other_token = _token(subject="auth0|other", permissions=("schedules:write",))
    no_permission_token = _token(subject="auth0|reader")
    try:
        owner = await context.client.get("/me", headers=_authorization(owner_token))
        owner_id = UUID(owner.json()["user_id"])
        other = await context.client.get("/me", headers=_authorization(other_token))
        assert other.status_code == 200
        profile_id = UUID(int=90)
        profile = CandidateProfile(
            profile_id=profile_id,
            user_id=owner_id,
            version=1,
            skills=("Python",),
        )
        async with context.session_factory() as session:
            session.add(CandidateProfileRow(id=profile_id, user_id=owner_id, created_at=_NOW))
            await session.flush()
            session.add(
                CandidateProfileVersionRow(
                    profile_id=profile_id,
                    version=1,
                    user_id=owner_id,
                    content_hash="a" * 64,
                    profile_data=profile.model_dump(mode="json"),
                    created_at=_NOW,
                )
            )
            await session.commit()
        schedule = await context.schedules.create(
            user_id=owner_id,
            values=ScheduleCreate(
                profile_id=profile_id,
                timezone="UTC",
                local_cron_expression="0 9 * * 1",
            ),
        )

        no_permission = await context.client.patch(
            f"/me/schedules/{schedule.id}",
            headers=_authorization(no_permission_token),
            json={"enabled": False},
        )
        cross_user = await context.client.patch(
            f"/me/schedules/{schedule.id}",
            headers=_authorization(other_token),
            json={"enabled": False},
        )
        unchanged = await context.schedules.get(user_id=owner_id, schedule_id=schedule.id)
    finally:
        await context.close()

    assert no_permission.status_code == 403
    assert cross_user.status_code == 404
    assert unchanged.enabled is True


@pytest.mark.asyncio
async def test_admin_and_dispatch_endpoints_enforce_principal_type_and_permission() -> None:
    context = await _api_context()
    regular = _token(subject="auth0|regular")
    admin = _token(subject="auth0|admin", permissions=("users:admin",))
    human_dispatcher = _token(
        subject="auth0|human-dispatcher",
        permissions=("runs:dispatch",),
    )
    service_dispatcher = _token(
        subject="dispatch-client@clients",
        permissions=("runs:dispatch",),
        service=True,
    )
    try:
        forbidden_admin = await context.client.post(
            "/admin/users",
            headers=_authorization(regular),
            json={"subject": "auth0|invited"},
        )
        created = await context.client.post(
            "/admin/users",
            headers=_authorization(admin),
            json={"subject": "auth0|invited"},
        )
        human_denied = await context.client.post(
            "/internal/dispatch",
            headers=_authorization(human_dispatcher),
        )
        service_allowed = await context.client.post(
            "/internal/dispatch",
            headers=_authorization(service_dispatcher),
        )
    finally:
        await context.close()

    assert forbidden_admin.status_code == 403
    assert created.status_code == 201
    assert human_denied.status_code == 403
    assert service_allowed.status_code == 200
    assert service_allowed.json()["claimed_count"] == 0
    assert context.dispatcher.calls == 1


@pytest.mark.asyncio
async def test_manual_run_uses_resolved_user_and_never_accepts_user_id_input() -> None:
    context = await _api_context()
    token = _token(subject="auth0|runner", permissions=("runs:create",))
    try:
        me = await context.client.get("/me", headers=_authorization(token))
        rejected = await context.client.post(
            "/me/search",
            headers=_authorization(token),
            json={"user_id": str(UUID(int=999))},
        )
        response = await context.client.post(
            "/me/search",
            headers=_authorization(token),
        )
    finally:
        await context.close()

    assert rejected.status_code == 422
    assert response.status_code == 200
    assert response.json() == {
        "search_run_id": str(UUID(int=700)),
        "status": "success",
    }
    assert context.manual_runs.user_ids == [UUID(me.json()["user_id"])]


@pytest.mark.asyncio
async def test_run_routes_exclude_internal_error_message_from_public_response() -> None:
    context = await _api_context(raise_app_exceptions=False)
    token = _token(subject="auth0|run-reader", permissions=("runs:read",))
    headers = _authorization(token)
    try:
        me = await context.client.get("/me", headers=headers)
        run = SearchRun(
            id=UUID(int=930),
            user_id=UUID(me.json()["user_id"]),
            profile_id=UUID(int=931),
            profile_version=1,
            trigger_type="manual",
            started_at=_NOW,
            completed_at=_NOW,
            status="partial_success",
            graph_version="graph-v1",
            configuration_version="config-v1",
            error_code="provider_partial_failure",
            error_message="provider:serpapi:provider_timeout",
        )
        context.runtime.use_cases.get_run = cast(GetRun, _GetRun(run))
        context.runtime.use_cases.list_runs = cast(ListRuns, _ListRuns(run))

        detail = await context.client.get(f"/me/runs/{run.id}", headers=headers)
        listing = await context.client.get("/me/runs", headers=headers)
    finally:
        await context.close()

    assert detail.status_code == 200
    assert listing.status_code == 200
    assert detail.json()["error_code"] == "provider_partial_failure"
    assert "error_message" not in detail.json()
    assert "error_message" not in listing.json()[0]


@pytest.mark.asyncio
async def test_resume_and_website_routes_pass_only_resolved_owner_to_personalization() -> None:
    context = await _api_context()
    token = _token(subject="auth0|profile-writer", permissions=("profile:write",))
    headers = _authorization(token)
    try:
        me = await context.client.get("/me", headers=headers)
        resume = await context.client.post(
            "/me/resume",
            headers=headers,
            files={"file": ("resume.txt", b"private resume text", "text/plain")},
        )
        websites = await context.client.post(
            "/me/websites",
            headers=headers,
            json={"website_urls": ["https://portfolio.example.test"]},
        )
    finally:
        await context.close()

    assert resume.status_code == 200
    assert websites.status_code == 200
    assert "private resume text" not in resume.text
    expected_user_id = UUID(me.json()["user_id"])
    assert [request.user_id for request in context.personalizer.requests] == [
        expected_user_id,
        expected_user_id,
    ]
    assert context.personalizer.requests[0].resume is not None
    assert context.personalizer.requests[1].website_urls == ("https://portfolio.example.test",)


@pytest.mark.asyncio
async def test_profile_route_maps_runtime_configuration_error_to_service_unavailable() -> None:
    context = await _api_context(raise_app_exceptions=False)
    context.runtime.use_cases.upload_websites = UploadWebsites(
        _misconfigured_personalization_context
    )
    token = _token(subject="auth0|profile-writer", permissions=("profile:write",))
    try:
        response = await context.client.post(
            "/me/websites",
            headers=_authorization(token),
            json={"website_urls": ["https://portfolio.example.test"]},
        )
    finally:
        await context.close()

    assert response.status_code == 503
    assert response.json() == {"detail": "service configuration unavailable"}


@pytest.mark.asyncio
async def test_profile_route_returns_safe_structured_output_failure() -> None:
    context = await _api_context(raise_app_exceptions=False)
    context.runtime.use_cases.upload_websites = UploadWebsites(_invalid_structured_output_context)
    token = _token(subject="auth0|profile-writer", permissions=("profile:write",))
    try:
        response = await context.client.post(
            "/me/websites",
            headers=_authorization(token),
            json={"website_urls": ["https://portfolio.example.test"]},
        )
    finally:
        await context.close()

    assert response.status_code == 502
    assert response.json() == {
        "detail": "LLM response did not match the required website profile schema",
        "error_code": "structured_output_invalid",
        "error_origin": "llm_response_parsing",
        "retryable": False,
    }


@pytest.mark.asyncio
async def test_preferences_route_configures_a_validated_job_email_destination() -> None:
    context = await _api_context()
    token = _token(subject="auth0|email-preferences", permissions=("profile:write",))
    headers = _authorization(token)
    try:
        me = await context.client.get("/me", headers=headers)
        user_id = UUID(me.json()["user_id"])
        profile = CandidateProfile(
            profile_id=UUID(int=920),
            user_id=user_id,
            version=1,
            current_titles=("Platform Engineer",),
        )
        async with context.session_factory() as session:
            session.add(CandidateProfileRow(id=profile.profile_id, user_id=user_id))
            await session.flush()
            session.add(
                CandidateProfileVersionRow(
                    profile_id=profile.profile_id,
                    version=profile.version,
                    user_id=user_id,
                    content_hash="a" * 64,
                    profile_data=profile.model_dump(mode="json"),
                )
            )
            await session.commit()

        response = await context.client.put(
            "/me/preferences",
            headers=headers,
            json={"notification_email": "Alli+jobs@Example.COM"},
        )
        invalid = await context.client.put(
            "/me/preferences",
            headers=headers,
            json={"notification_email": "not-an-email"},
        )
    finally:
        await context.close()

    assert response.status_code == 200
    assert response.json()["notification_email"] == "Alli+jobs@example.com"
    assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_preferences_get_put_and_patch_have_distinct_update_semantics() -> None:
    context = await _api_context()
    token = _token(
        subject="auth0|preference-management",
        permissions=("profile:read", "profile:write"),
    )
    headers = _authorization(token)
    try:
        me = await context.client.get("/me", headers=headers)
        user_id = UUID(me.json()["user_id"])
        profile = CandidateProfile(
            profile_id=UUID(int=921),
            user_id=user_id,
            version=1,
            current_titles=("Platform Engineer",),
        )
        async with context.session_factory() as session:
            session.add(CandidateProfileRow(id=profile.profile_id, user_id=user_id))
            await session.flush()
            session.add(
                CandidateProfileVersionRow(
                    profile_id=profile.profile_id,
                    version=profile.version,
                    user_id=user_id,
                    content_hash="b" * 64,
                    profile_data=profile.model_dump(mode="json"),
                )
            )
            await session.commit()

        initial = await context.client.get("/me/preferences", headers=headers)
        replaced = await context.client.put(
            "/me/preferences",
            headers=headers,
            json={
                "desired_titles": ["Platform Engineer"],
                "preferred_locations": ["Lagos, Nigeria"],
                "residence_country": "ng",
                "notification_email": "jobs@example.com",
            },
        )
        current = await context.client.get("/me/preferences", headers=headers)
        patched = await context.client.patch(
            "/me/preferences",
            headers=headers,
            json={"desired_titles": ["Backend Engineer", "Platform Engineer"]},
        )
        cleared = await context.client.patch(
            "/me/preferences",
            headers=headers,
            json={"preferred_locations": [], "notification_email": None},
        )
        put_again = await context.client.put(
            "/me/preferences",
            headers=headers,
            json={"desired_titles": ["Site Reliability Engineer"]},
        )
        empty_patch = await context.client.patch(
            "/me/preferences",
            headers=headers,
            json={},
        )
        invalid_null = await context.client.patch(
            "/me/preferences",
            headers=headers,
            json={"desired_titles": None},
        )
        invalid_salary = await context.client.patch(
            "/me/preferences",
            headers=headers,
            json={"minimum_salary": 10_000_000},
        )
        after_invalid = await context.client.get("/me/preferences", headers=headers)
    finally:
        await context.close()

    assert initial.status_code == 200
    assert initial.json()["desired_titles"] == []
    assert replaced.status_code == 200
    assert replaced.json()["residence_country"] == "NG"
    assert current.json() == replaced.json()
    assert patched.status_code == 200
    assert patched.json()["desired_titles"] == ["Backend Engineer", "Platform Engineer"]
    assert patched.json()["preferred_locations"] == ["Lagos, Nigeria"]
    assert patched.json()["notification_email"] == "jobs@example.com"
    assert cleared.status_code == 200
    assert cleared.json()["preferred_locations"] == []
    assert cleared.json()["notification_email"] is None
    assert put_again.status_code == 200
    assert put_again.json()["desired_titles"] == ["Site Reliability Engineer"]
    assert put_again.json()["residence_country"] is None
    assert put_again.json()["preferred_locations"] == []
    assert empty_patch.status_code == 422
    assert invalid_null.status_code == 422
    assert invalid_salary.status_code == 422
    assert after_invalid.json()["minimum_salary"] is None


@pytest.mark.asyncio
async def test_preferences_read_and_write_permissions_are_enforced_independently() -> None:
    context = await _api_context()
    write_only = _authorization(
        _token(subject="auth0|preference-writer", permissions=("profile:write",))
    )
    read_only = _authorization(
        _token(subject="auth0|preference-reader", permissions=("profile:read",))
    )
    try:
        denied_read = await context.client.get("/me/preferences", headers=write_only)
        denied_patch = await context.client.patch(
            "/me/preferences",
            headers=read_only,
            json={"desired_titles": ["Platform Engineer"]},
        )
    finally:
        await context.close()

    assert denied_read.status_code == 403
    assert denied_patch.status_code == 403
