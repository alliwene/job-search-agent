"""Schedule CRUD, ownership, and leased-claim persistence tests."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from job_notifier.domain.profiles import CandidateProfile
from job_notifier.exceptions import EntityNotFoundError, ScheduleClaimLostError
from job_notifier.persistence.orm import (
    Base,
    CandidateProfileRow,
    CandidateProfileVersionRow,
    UserRow,
)
from job_notifier.persistence.unit_of_work import SqlAlchemyUnitOfWork
from job_notifier.scheduling.models import ScheduleCreate, ScheduleUpdate
from job_notifier.scheduling.service import ScheduleService

_NOW = datetime(2026, 3, 28, 12, 0, tzinfo=UTC)
_USER_ID = UUID(int=1)
_OTHER_USER_ID = UUID(int=2)
_PROFILE_ID = UUID(int=3)


async def _database() -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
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
    profile = CandidateProfile(
        profile_id=_PROFILE_ID,
        user_id=_USER_ID,
        version=1,
        skills=("Python",),
    )
    async with session_factory() as session:
        session.add_all(
            (
                UserRow(id=_USER_ID, is_active=True, created_at=_NOW, updated_at=_NOW),
                UserRow(
                    id=_OTHER_USER_ID,
                    is_active=True,
                    created_at=_NOW,
                    updated_at=_NOW,
                ),
            )
        )
        await session.flush()
        session.add(CandidateProfileRow(id=_PROFILE_ID, user_id=_USER_ID, created_at=_NOW))
        await session.flush()
        session.add(
            CandidateProfileVersionRow(
                profile_id=_PROFILE_ID,
                version=1,
                user_id=_USER_ID,
                content_hash="a" * 64,
                profile_data=profile.model_dump(mode="json"),
                created_at=_NOW,
            )
        )
        await session.commit()
    return engine, session_factory


@pytest.mark.asyncio
async def test_schedule_service_supports_multiple_owner_scoped_schedules_and_crud() -> None:
    engine, session_factory = await _database()
    identifiers = iter((UUID(int=10), UUID(int=11)))
    service = ScheduleService(
        unit_of_work_factory=lambda: SqlAlchemyUnitOfWork(session_factory),
        clock=lambda: _NOW,
        uuid_factory=lambda: next(identifiers),
    )
    try:
        daily = await service.create(
            user_id=_USER_ID,
            values=ScheduleCreate(
                profile_id=_PROFILE_ID,
                timezone="Europe/London",
                local_cron_expression="0 9 * * *",
            ),
        )
        weekly = await service.create(
            user_id=_USER_ID,
            values=ScheduleCreate(
                profile_id=_PROFILE_ID,
                timezone="Africa/Lagos",
                local_cron_expression="30 12 * * 3",
            ),
        )

        assert daily.next_run_at == datetime(2026, 3, 29, 8, 0, tzinfo=UTC)
        assert len(await service.list_for_user(user_id=_USER_ID)) == 2
        assert await service.get(user_id=_USER_ID, schedule_id=weekly.id) == weekly
        with pytest.raises(EntityNotFoundError):
            await service.get(user_id=_OTHER_USER_ID, schedule_id=daily.id)

        updated = await service.update(
            user_id=_USER_ID,
            schedule_id=daily.id,
            values=ScheduleUpdate(
                timezone="Africa/Lagos",
                local_cron_expression="0 7 * * 1",
            ),
        )
        assert updated.next_run_at == datetime(2026, 3, 30, 6, 0, tzinfo=UTC)

        disabled = await service.update(
            user_id=_USER_ID,
            schedule_id=daily.id,
            values=ScheduleUpdate(enabled=False),
        )
        assert disabled.enabled is False
        assert disabled.next_run_at is None

        await service.delete(user_id=_USER_ID, schedule_id=weekly.id)
        assert await service.list_for_user(user_id=_USER_ID) == (disabled,)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_due_claim_is_leased_recoverable_and_token_guarded() -> None:
    engine, session_factory = await _database()
    service = ScheduleService(
        unit_of_work_factory=lambda: SqlAlchemyUnitOfWork(session_factory),
        clock=lambda: _NOW,
        uuid_factory=lambda: UUID(int=20),
    )
    try:
        schedule = await service.create(
            user_id=_USER_ID,
            values=ScheduleCreate(
                profile_id=_PROFILE_ID,
                timezone="UTC",
                local_cron_expression="0 13 * * *",
            ),
        )
        assert schedule.next_run_at is not None
        due_at = schedule.next_run_at

        first = await service.claim_due(now=due_at, limit=10, lease_seconds=300)
        assert len(first) == 1
        assert first[0].scheduled_for == due_at
        assert await service.claim_due(now=due_at, limit=10, lease_seconds=300) == ()

        assert await service.release_claim(first[0]) is True
        second = await service.claim_due(now=due_at, limit=10, lease_seconds=300)
        assert len(second) == 1
        assert second[0].claim_token != first[0].claim_token

        reclaimed = await service.claim_due(
            now=due_at + timedelta(seconds=301),
            limit=10,
            lease_seconds=300,
        )
        assert len(reclaimed) == 1
        assert reclaimed[0].claim_token != second[0].claim_token
        with pytest.raises(ScheduleClaimLostError):
            await service.complete_claim(
                claim=second[0],
                completed_at=due_at + timedelta(seconds=302),
            )

        completed_at = due_at + timedelta(seconds=302)
        advanced = await service.complete_claim(claim=reclaimed[0], completed_at=completed_at)
        assert advanced.last_run_at == completed_at
        assert advanced.next_run_at == datetime(2026, 3, 29, 13, 0, tzinfo=UTC)
        assert await service.release_claim(second[0]) is False

        async with SqlAlchemyUnitOfWork(session_factory) as unit_of_work:
            await unit_of_work.users.set_active(_USER_ID, is_active=False)
            await unit_of_work.commit()
        assert (
            await service.claim_due(
                now=advanced.next_run_at,
                limit=10,
                lease_seconds=300,
            )
            == ()
        )
    finally:
        await engine.dispose()
