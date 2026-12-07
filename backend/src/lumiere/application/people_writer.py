from collections.abc import Callable

from lumiere.application.batch_writer import BatchWriter
from lumiere.application.ports.people import (
    PeopleUnitOfWork,
    PeopleUnitOfWorkFactory,
    PeopleWriteEvent,
)
from lumiere.application.ports.persistence import ObserveWrite
from lumiere.domain.people import PersonSummary


async def _upsert_people(
    uow: PeopleUnitOfWork, batch: tuple[PersonSummary, ...]
) -> None:
    await uow.people.upsert_batch(batch)


class PeopleWriter(BatchWriter[PersonSummary, PeopleUnitOfWork]):
    def __init__(
        self,
        uow_factory: PeopleUnitOfWorkFactory,
        *,
        max_pending: int = 1024,
        max_concurrent: int = 10,
        attempt_timeout: float = 5,
        max_attempts: int = 3,
        retry_delay: float = 1,
        shutdown_timeout: float = 5,
        report: Callable[[PeopleWriteEvent], None] | None = None,
        observe: ObserveWrite | None = None,
    ) -> None:
        super().__init__(
            uow_factory,
            _upsert_people,
            name="people",
            max_pending=max_pending,
            max_concurrent=max_concurrent,
            attempt_timeout=attempt_timeout,
            max_attempts=max_attempts,
            retry_delay=retry_delay,
            shutdown_timeout=shutdown_timeout,
            report=report,
            observe=observe,
        )
