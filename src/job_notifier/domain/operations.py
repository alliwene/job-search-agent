"""Transport-neutral operational status values."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Readiness:
    """Non-sensitive process readiness state."""

    ready: bool
    database: bool
    migrations: bool
