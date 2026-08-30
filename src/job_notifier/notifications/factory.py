"""Production composition for the configured notification channel."""

from job_notifier.config import Settings
from job_notifier.exceptions import ConfigurationError
from job_notifier.graph.context import NotificationCoordinator
from job_notifier.notifications.resend import ResendEmailProvider
from job_notifier.notifications.service import EmailNotificationCoordinator
from job_notifier.persistence.database import Database
from job_notifier.persistence.history import create_search_history_service
from job_notifier.persistence.unit_of_work import SqlAlchemyUnitOfWork


def create_notification_coordinator(
    *,
    settings: Settings,
    database: Database,
) -> NotificationCoordinator | None:
    """Return the enabled coordinator, or no coordinator for explicit opt-out."""
    notification_settings = settings.notifications
    if not notification_settings.enabled:
        return None
    if notification_settings.provider != "resend" or notification_settings.api_key is None:
        raise ConfigurationError("enabled email delivery requires a configured Resend provider")

    def unit_of_work_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(database.session_factory)

    return EmailNotificationCoordinator(
        unit_of_work_factory=unit_of_work_factory,
        history=create_search_history_service(database),
        provider=ResendEmailProvider(
            api_key=notification_settings.api_key.get_secret_value(),
            sender=notification_settings.sender,
            base_url=notification_settings.base_url,
            timeout_seconds=notification_settings.timeout_seconds,
            max_response_bytes=notification_settings.max_response_bytes,
            retry_attempts=notification_settings.retry_attempts,
            retry_backoff_seconds=notification_settings.retry_backoff_seconds,
        ),
    )
