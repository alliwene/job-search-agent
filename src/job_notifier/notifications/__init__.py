"""Email digest composition, persistence coordination, and provider adapters."""

from job_notifier.notifications.factory import create_notification_coordinator
from job_notifier.notifications.resend import ResendEmailProvider
from job_notifier.notifications.service import EmailNotificationCoordinator

__all__ = [
    "EmailNotificationCoordinator",
    "ResendEmailProvider",
    "create_notification_coordinator",
]
