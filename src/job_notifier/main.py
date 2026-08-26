"""Minimal runnable composition root for the foundation phase."""

import logging

from job_notifier.config import get_settings
from job_notifier.logging import configure_logging


def run() -> None:
    """Validate configuration and report readiness without touching the database schema."""
    settings = get_settings()
    logger = configure_logging(settings)
    logger.info(
        "application_ready",
        extra={
            "configuration_version": settings.configuration_version,
            "operation": "startup",
            "status": "ready",
        },
    )


if __name__ == "__main__":
    logging.captureWarnings(capture=True)
    run()
