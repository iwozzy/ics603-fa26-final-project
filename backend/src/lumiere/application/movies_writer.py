from collections.abc import Callable

from lumiere.application.batch_writer import BatchWriter
from lumiere.application.ports.movies import MoviesUnitOfWork, MoviesUnitOfWorkFactory
from lumiere.application.ports.persistence import ObserveWrite, WriteEvent
from lumiere.domain.movie_search import MovieSearchCandidate


async def _upsert_movies(
    uow: MoviesUnitOfWork, batch: tuple[MovieSearchCandidate, ...]
) -> None:
    await uow.movies.upsert_batch(batch)


class MoviesWriter(BatchWriter[MovieSearchCandidate, MoviesUnitOfWork]):
    def __init__(
        self,
        uow_factory: MoviesUnitOfWorkFactory,
        *,
        max_pending: int = 1024,
        max_concurrent: int = 10,
        attempt_timeout: float = 5,
        max_attempts: int = 3,
        retry_delay: float = 1,
        shutdown_timeout: float = 5,
        report: Callable[[WriteEvent], None] | None = None,
        observe: ObserveWrite | None = None,
    ) -> None:
        super().__init__(
            uow_factory,
            _upsert_movies,
            name="movies",
            max_pending=max_pending,
            max_concurrent=max_concurrent,
            attempt_timeout=attempt_timeout,
            max_attempts=max_attempts,
            retry_delay=retry_delay,
            shutdown_timeout=shutdown_timeout,
            report=report,
            observe=observe,
        )
