from collections.abc import Callable

from lumiere.application.batch_writer import BatchWriter
from lumiere.application.ports.movie_credits import (
    MovieCreditsEntry,
    MovieCreditsUnitOfWork,
    MovieCreditsUnitOfWorkFactory,
    StampOnly,
)
from lumiere.application.ports.persistence import ObserveWrite, WriteEvent
from lumiere.domain.movie_credits import HydratedMovie


async def _write_movie_credits(
    uow: MovieCreditsUnitOfWork, batch: tuple[MovieCreditsEntry, ...]
) -> None:
    hydrated = [entry for entry in batch if isinstance(entry, HydratedMovie)]
    stamp_only = [entry.provider_id for entry in batch if isinstance(entry, StampOnly)]
    await uow.movie_credits.write(hydrated, stamp_only)


class MovieCreditsWriter(BatchWriter[MovieCreditsEntry, MovieCreditsUnitOfWork]):
    """Writes movies fetched on the request path after the response, one statement a batch."""

    def __init__(
        self,
        uow_factory: MovieCreditsUnitOfWorkFactory,
        *,
        max_pending: int = 1024,
        max_concurrent: int = 10,
        attempt_timeout: float = 30,
        max_attempts: int = 3,
        retry_delay: float = 1,
        shutdown_timeout: float = 5,
        report: Callable[[WriteEvent], None] | None = None,
        observe: ObserveWrite | None = None,
    ) -> None:
        super().__init__(
            uow_factory,
            _write_movie_credits,
            name="movie_credits",
            max_pending=max_pending,
            max_concurrent=max_concurrent,
            attempt_timeout=attempt_timeout,
            max_attempts=max_attempts,
            retry_delay=retry_delay,
            shutdown_timeout=shutdown_timeout,
            report=report,
            observe=observe,
        )
