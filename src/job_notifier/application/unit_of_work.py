"""Application transaction factory type."""

from collections.abc import Callable

from job_notifier.domain.unit_of_work import (
    JobReaderUnitOfWork,
    ProfileReaderUnitOfWork,
    RunReaderUnitOfWork,
    UserUnitOfWork,
)

JobUnitOfWorkFactory = Callable[[], JobReaderUnitOfWork]
ProfileUnitOfWorkFactory = Callable[[], ProfileReaderUnitOfWork]
RunUnitOfWorkFactory = Callable[[], RunReaderUnitOfWork]
UserUnitOfWorkFactory = Callable[[], UserUnitOfWork]
