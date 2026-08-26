"""Common ownership-scoped repository vocabulary."""

from typing import Protocol, TypeVar
from uuid import UUID

_EntityT_co = TypeVar("_EntityT_co", covariant=True)


class UserScopedReader(Protocol[_EntityT_co]):
    """A read boundary that cannot omit its owning user identifier."""

    async def get(self, *, user_id: UUID, entity_id: UUID) -> _EntityT_co | None:
        """Return an entity only when it belongs to the supplied user."""
        ...
