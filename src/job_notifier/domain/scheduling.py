"""Pure recurring-schedule validation and timezone-aware occurrence calculation."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import CroniterBadCronError, croniter


def normalize_cron_expression(expression: str) -> str:
    """Validate a strict five-field cron expression and normalize whitespace."""
    normalized = " ".join(expression.split())
    if len(normalized.split()) != 5 or not croniter.is_valid(normalized, strict=True):
        raise ValueError("local_cron_expression must be a valid five-field cron expression")
    return normalized


def next_utc_occurrence(
    *,
    expression: str,
    timezone: str,
    after: datetime,
) -> datetime:
    """Return the first local-time cron occurrence strictly after an aware instant."""
    if after.tzinfo is None or after.utcoffset() is None:
        raise ValueError("schedule calculation requires a timezone-aware datetime")
    normalized = normalize_cron_expression(expression)
    try:
        local_timezone = ZoneInfo(timezone)
    except ZoneInfoNotFoundError as error:
        raise ValueError("timezone must be a valid IANA timezone") from error
    try:
        occurrence = croniter(
            normalized,
            after.astimezone(local_timezone),
            ret_type=datetime,
            max_years_between_matches=10,
        ).get_next(datetime)
    except CroniterBadCronError as error:
        raise ValueError("local_cron_expression has no valid future occurrence") from error
    if not isinstance(occurrence, datetime) or occurrence.tzinfo is None:
        raise ValueError("schedule calculation did not produce an aware datetime")
    return occurrence.astimezone(UTC)


__all__ = ["next_utc_occurrence", "normalize_cron_expression"]
