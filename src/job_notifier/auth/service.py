"""Transactional external identity resolution and invite onboarding."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError

from job_notifier.auth.exceptions import AuthenticationError, AuthorizationError
from job_notifier.auth.models import AuthenticatedPrincipal, PrincipalType, UserIdentity
from job_notifier.domain.models import User
from job_notifier.persistence.unit_of_work import UnitOfWork

UnitOfWorkFactory = Callable[[], UnitOfWork]
Clock = Callable[[], datetime]
UuidFactory = Callable[[], UUID]


class IdentityService:
    """Map validated subjects to active local users without retaining their tokens."""

    def __init__(
        self,
        *,
        unit_of_work_factory: UnitOfWorkFactory,
        provider: str,
        auto_provision_users: bool,
        clock: Clock | None = None,
        uuid_factory: UuidFactory = uuid4,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._provider = provider
        self._auto_provision_users = auto_provision_users
        self._clock = clock or (lambda: datetime.now(UTC))
        self._uuid_factory = uuid_factory

    async def resolve(self, principal: AuthenticatedPrincipal) -> AuthenticatedPrincipal:
        """Resolve a human subject, provisioning it once when invite onboarding allows."""
        if principal.principal_type is PrincipalType.SERVICE:
            return principal
        if principal.user_id is not None:
            raise AuthenticationError("unresolved access token principal expected")
        now = self._now()
        try:
            return await self._resolve_or_create(principal=principal, now=now)
        except IntegrityError:
            # A concurrent first request may win the unique external-subject insert.
            return await self._resolve_existing(principal=principal, now=now)

    async def provision(
        self,
        *,
        issuer: str,
        subject: str,
        is_active: bool = True,
    ) -> User:
        """Pre-provision an approved Auth0 identity from a trusted admin endpoint."""
        now = self._now()
        user_id = self._uuid_factory()
        identity_id = self._uuid_factory()
        user = User(
            id=user_id,
            is_active=is_active,
            created_at=now,
            updated_at=now,
        )
        async with self._unit_of_work_factory() as unit_of_work:
            existing = await unit_of_work.user_identities.get_external(
                provider=self._provider,
                issuer=issuer,
                subject=subject,
            )
            if existing is not None:
                raise AuthorizationError("external identity is already provisioned")
            await unit_of_work.users.add(user)
            await unit_of_work.flush()
            await unit_of_work.user_identities.add(
                UserIdentity(
                    id=identity_id,
                    user_id=user_id,
                    provider=self._provider,
                    issuer=issuer,
                    subject=subject,
                    created_at=now,
                    last_seen_at=now,
                )
            )
            await unit_of_work.commit()
        return user

    async def _resolve_or_create(
        self,
        *,
        principal: AuthenticatedPrincipal,
        now: datetime,
    ) -> AuthenticatedPrincipal:
        async with self._unit_of_work_factory() as unit_of_work:
            identity = await unit_of_work.user_identities.get_external(
                provider=self._provider,
                issuer=principal.issuer,
                subject=principal.subject,
            )
            if identity is None:
                if not self._auto_provision_users:
                    raise AuthorizationError("authenticated user has not been invited")
                user_id = self._uuid_factory()
                await unit_of_work.users.add(
                    User(
                        id=user_id,
                        is_active=True,
                        created_at=now,
                        updated_at=now,
                    )
                )
                await unit_of_work.flush()
                await unit_of_work.user_identities.add(
                    UserIdentity(
                        id=self._uuid_factory(),
                        user_id=user_id,
                        provider=self._provider,
                        issuer=principal.issuer,
                        subject=principal.subject,
                        created_at=now,
                        last_seen_at=now,
                    )
                )
            else:
                user_id = identity.user_id
                await unit_of_work.user_identities.touch(identity.id, last_seen_at=now)
            user = await unit_of_work.users.get(user_id)
            if user is None:
                raise AuthenticationError("external identity has no local user")
            if not user.is_active:
                raise AuthorizationError("local user is inactive")
            await unit_of_work.commit()
            return principal.with_user_id(user.id)

    async def _resolve_existing(
        self,
        *,
        principal: AuthenticatedPrincipal,
        now: datetime,
    ) -> AuthenticatedPrincipal:
        async with self._unit_of_work_factory() as unit_of_work:
            identity = await unit_of_work.user_identities.get_external(
                provider=self._provider,
                issuer=principal.issuer,
                subject=principal.subject,
            )
            if identity is None:
                raise AuthenticationError("external identity could not be resolved")
            user = await unit_of_work.users.get(identity.user_id)
            if user is None:
                raise AuthenticationError("external identity has no local user")
            if not user.is_active:
                raise AuthorizationError("local user is inactive")
            await unit_of_work.user_identities.touch(identity.id, last_seen_at=now)
            await unit_of_work.commit()
            return principal.with_user_id(user.id)

    def _now(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("identity clock must be timezone-aware")
        return now


__all__ = ["IdentityService"]
