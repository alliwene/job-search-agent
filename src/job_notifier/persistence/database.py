"""Async SQLAlchemy engine and session lifecycle."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from job_notifier.config import DatabaseSettings


class Database:
    """Own the process-level engine while keeping sessions request/run scoped."""

    def __init__(self, settings: DatabaseSettings) -> None:
        self._engine = create_async_engine(
            settings.sqlalchemy_url,
            echo=settings.echo,
            max_overflow=settings.max_overflow,
            pool_pre_ping=True,
            pool_size=settings.pool_size,
            pool_timeout=settings.pool_timeout_seconds,
        )
        self._session_factory = async_sessionmaker(
            bind=self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    @property
    def engine(self) -> AsyncEngine:
        """Return the engine for migrations/health checks at the composition root."""
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        """Return the factory used by transactional units of work."""
        return self._session_factory

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """Yield an isolated session and guarantee rollback/close on failure."""
        session = self._session_factory()
        try:
            yield session
        except BaseException:
            await session.rollback()
            raise
        finally:
            await session.close()

    async def dispose(self) -> None:
        """Release connection-pool resources during graceful shutdown."""
        await self._engine.dispose()
