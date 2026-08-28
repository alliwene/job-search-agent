"""Ownership-scoped profile-source repository."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol, overload
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from job_notifier.domain.enums import ProfileSourceType
from job_notifier.domain.models import ProfileFacts, ProfileSource
from job_notifier.persistence.orm import ProfileSourceRow


class ProfileSourceRepository(Protocol):
    """Immutable source history with explicit active-source transitions."""

    async def find_processed(self, *, user_id: UUID, processing_key: str) -> ProfileSource | None:
        """Find source evidence already produced by an identical pipeline input."""
        ...

    async def list_active(self, *, user_id: UUID) -> Sequence[ProfileSource]:
        """List the current usable sources for one user."""
        ...

    async def add(self, source: ProfileSource, *, superseded_at: datetime) -> None:
        """Add source evidence and supersede the previous record in the same source slot."""
        ...

    async def activate(
        self,
        *,
        user_id: UUID,
        source_id: UUID,
        superseded_at: datetime,
    ) -> ProfileSource | None:
        """Reactivate historical evidence while superseding its current source slot."""
        ...

    async def deactivate_slot(
        self,
        *,
        user_id: UUID,
        source_type: ProfileSourceType,
        source_key: str,
        superseded_at: datetime,
    ) -> None:
        """Deactivate the current source in a slot without deleting its history."""
        ...


class SqlAlchemyProfileSourceRepository:
    """SQLAlchemy implementation of immutable source history."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_processed(self, *, user_id: UUID, processing_key: str) -> ProfileSource | None:
        statement = select(ProfileSourceRow).where(
            ProfileSourceRow.user_id == user_id,
            ProfileSourceRow.processing_key == processing_key,
        )
        result = await self._session.execute(statement)
        row = result.scalar_one_or_none()
        return self._to_domain(row) if row else None

    async def list_active(self, *, user_id: UUID) -> Sequence[ProfileSource]:
        statement = (
            select(ProfileSourceRow)
            .where(ProfileSourceRow.user_id == user_id, ProfileSourceRow.is_active.is_(True))
            .order_by(ProfileSourceRow.ingested_at, ProfileSourceRow.id)
        )
        result = await self._session.execute(statement)
        return tuple(self._to_domain(row) for row in result.scalars())

    async def add(self, source: ProfileSource, *, superseded_at: datetime) -> None:
        if not source.is_active:
            raise ValueError("new profile source must be active")
        await self._supersede_slot(
            user_id=source.user_id,
            source_type=source.source_type,
            source_key=source.source_key,
            except_source_id=None,
            superseded_at=superseded_at,
        )
        self._session.add(
            ProfileSourceRow(
                id=source.id,
                user_id=source.user_id,
                source_type=source.source_type.value,
                source_key=source.source_key,
                source_uri=source.source_uri,
                original_filename=source.original_filename,
                content_hash=source.content_hash,
                processing_key=source.processing_key,
                facts=source.facts.model_dump(mode="json"),
                parser_version=source.parser_version,
                extractor_version=source.extractor_version,
                prompt_version=source.prompt_version,
                model_name=source.model_name,
                ingested_at=source.ingested_at,
                fetched_at=source.fetched_at,
                http_status=source.http_status,
                is_active=True,
                superseded_at=None,
            )
        )

    async def activate(
        self,
        *,
        user_id: UUID,
        source_id: UUID,
        superseded_at: datetime,
    ) -> ProfileSource | None:
        statement = select(ProfileSourceRow).where(
            ProfileSourceRow.user_id == user_id,
            ProfileSourceRow.id == source_id,
        )
        result = await self._session.execute(statement)
        row = result.scalar_one_or_none()
        if row is None:
            return None
        await self._supersede_slot(
            user_id=user_id,
            source_type=ProfileSourceType(row.source_type),
            source_key=row.source_key,
            except_source_id=row.id,
            superseded_at=superseded_at,
        )
        row.is_active = True
        row.superseded_at = None
        return self._to_domain(row)

    async def deactivate_slot(
        self,
        *,
        user_id: UUID,
        source_type: ProfileSourceType,
        source_key: str,
        superseded_at: datetime,
    ) -> None:
        await self._supersede_slot(
            user_id=user_id,
            source_type=source_type,
            source_key=source_key,
            except_source_id=None,
            superseded_at=superseded_at,
        )

    async def _supersede_slot(
        self,
        *,
        user_id: UUID,
        source_type: ProfileSourceType,
        source_key: str,
        except_source_id: UUID | None,
        superseded_at: datetime,
    ) -> None:
        statement = (
            update(ProfileSourceRow)
            .where(
                ProfileSourceRow.user_id == user_id,
                ProfileSourceRow.source_type == source_type.value,
                ProfileSourceRow.source_key == source_key,
                ProfileSourceRow.is_active.is_(True),
            )
            .values(is_active=False, superseded_at=superseded_at)
        )
        if except_source_id is not None:
            statement = statement.where(ProfileSourceRow.id != except_source_id)
        await self._session.execute(statement)

    @staticmethod
    def _to_domain(row: ProfileSourceRow) -> ProfileSource:
        return ProfileSource(
            id=row.id,
            user_id=row.user_id,
            source_type=ProfileSourceType(row.source_type),
            source_key=row.source_key,
            source_uri=row.source_uri,
            original_filename=row.original_filename,
            content_hash=row.content_hash,
            processing_key=row.processing_key,
            facts=ProfileFacts.model_validate(row.facts),
            parser_version=row.parser_version,
            extractor_version=row.extractor_version,
            prompt_version=row.prompt_version,
            model_name=row.model_name,
            ingested_at=_as_aware_utc(row.ingested_at),
            fetched_at=_as_aware_utc(row.fetched_at),
            http_status=row.http_status,
            is_active=row.is_active,
            superseded_at=_as_aware_utc(row.superseded_at),
        )


@overload
def _as_aware_utc(value: datetime) -> datetime: ...


@overload
def _as_aware_utc(value: None) -> None: ...


def _as_aware_utc(value: datetime | None) -> datetime | None:
    """Normalize timestamps from dialects that discard otherwise-known UTC timezone metadata."""
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        return value.replace(tzinfo=UTC)
    return value
