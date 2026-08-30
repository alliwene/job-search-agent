"""Console entry point for readiness, schedule management, and finite workers."""

import argparse
import asyncio
import json
from collections.abc import Sequence
from uuid import UUID

from job_notifier.config import Settings, get_settings
from job_notifier.logging import configure_logging
from job_notifier.main import run
from job_notifier.scheduling.commands import (
    create_schedule_command,
    delete_schedule_command,
    dispatch_due_command,
    list_schedules_command,
    run_now_command,
    update_schedule_command,
)
from job_notifier.scheduling.models import ScheduleCreate, ScheduleUpdate


def main(argv: Sequence[str] | None = None) -> None:
    """Run one finite command; no command retains database or HTTP resources."""
    arguments = _parser().parse_args(argv)
    if arguments.command in {None, "status"}:
        run()
        return
    settings = get_settings()
    logger = configure_logging(settings)
    if arguments.command == "api":
        import uvicorn

        uvicorn.run(
            "job_notifier.api.app:create_app",
            host=arguments.host or settings.server.host,
            port=arguments.port or settings.server.port,
            log_level=settings.log_level.lower(),
            factory=True,
        )
        return
    if arguments.command == "dispatch-due":
        result = asyncio.run(dispatch_due_command(settings))
        logger.info(
            "dispatch_due_complete",
            extra={
                "operation": "dispatch_due",
                "status": "complete" if result.failed_count == 0 else "partial_failure",
                "claimed_count": result.claimed_count,
                "succeeded_count": result.succeeded_count,
                "failed_count": result.failed_count,
            },
        )
        print(result.model_dump_json(indent=2))
        return
    if arguments.command == "run-now":
        result = asyncio.run(run_now_command(settings, user_id=arguments.user_id))
        print(result.model_dump_json(indent=2))
        return
    _run_schedule_command(arguments, settings)


def _run_schedule_command(arguments: argparse.Namespace, settings: Settings) -> None:
    if arguments.schedule_command == "create":
        schedule = asyncio.run(
            create_schedule_command(
                settings,
                user_id=arguments.user_id,
                values=ScheduleCreate(
                    profile_id=arguments.profile_id,
                    timezone=arguments.timezone,
                    local_cron_expression=arguments.cron,
                    enabled=not arguments.disabled,
                ),
            )
        )
        print(schedule.model_dump_json(indent=2))
        return
    if arguments.schedule_command == "list":
        schedules = asyncio.run(list_schedules_command(settings, user_id=arguments.user_id))
        print(
            json.dumps(
                [schedule.model_dump(mode="json") for schedule in schedules],
                indent=2,
            )
        )
        return
    if arguments.schedule_command == "update":
        schedule = asyncio.run(
            update_schedule_command(
                settings,
                user_id=arguments.user_id,
                schedule_id=arguments.schedule_id,
                values=ScheduleUpdate(
                    profile_id=arguments.profile_id,
                    timezone=arguments.timezone,
                    local_cron_expression=arguments.cron,
                    enabled=arguments.enabled,
                ),
            )
        )
        print(schedule.model_dump_json(indent=2))
        return
    if arguments.schedule_command == "delete":
        asyncio.run(
            delete_schedule_command(
                settings,
                user_id=arguments.user_id,
                schedule_id=arguments.schedule_id,
            )
        )
        print(json.dumps({"deleted": True, "schedule_id": str(arguments.schedule_id)}))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="job-notifier")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("status", help="validate settings and report readiness")
    api = commands.add_parser("api", help="serve the authenticated management API")
    api.add_argument("--host")
    api.add_argument("--port", type=int)
    commands.add_parser("dispatch-due", help="claim and execute one finite due-schedule batch")
    run_now = commands.add_parser("run-now", help="run immediately for a trusted internal user")
    run_now.add_argument("--user-id", type=UUID, required=True)

    schedule = commands.add_parser("schedule", help="manage schedules from a trusted environment")
    schedule_commands = schedule.add_subparsers(dest="schedule_command", required=True)
    create = schedule_commands.add_parser("create")
    create.add_argument("--user-id", type=UUID, required=True)
    create.add_argument("--profile-id", type=UUID, required=True)
    create.add_argument("--timezone", required=True)
    create.add_argument("--cron", required=True)
    create.add_argument("--disabled", action="store_true")

    list_command = schedule_commands.add_parser("list")
    list_command.add_argument("--user-id", type=UUID, required=True)

    update = schedule_commands.add_parser("update")
    update.add_argument("--user-id", type=UUID, required=True)
    update.add_argument("--schedule-id", type=UUID, required=True)
    update.add_argument("--profile-id", type=UUID)
    update.add_argument("--timezone")
    update.add_argument("--cron")
    enabled = update.add_mutually_exclusive_group()
    enabled.add_argument("--enable", action="store_true", dest="enabled", default=None)
    enabled.add_argument("--disable", action="store_false", dest="enabled")

    delete = schedule_commands.add_parser("delete")
    delete.add_argument("--user-id", type=UUID, required=True)
    delete.add_argument("--schedule-id", type=UUID, required=True)
    return parser
