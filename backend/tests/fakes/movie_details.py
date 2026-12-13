from dataclasses import replace
from datetime import datetime
from types import TracebackType
from typing import Self
from uuid import UUID

from lumiere.application.ports.movie_details import MovieDetailsRepository, StoredMovie
from lumiere.domain.movie_details import MovieDetails, StoredCredit


def stored_movie(
    details: MovieDetails, hydrated_at: datetime | None = None
) -> StoredMovie:
    """A stored movie from served details: TMDB id = movie id, credit i gets row id i+1."""
    credits = None
    if details.credits is not None:
        credits = tuple(
            StoredCredit(
                credit, row_id=index + 1, provider_credit_id=f"credit-{index + 1}"
            )
            for index, credit in enumerate(details.credits)
        )
    return StoredMovie(replace(details, credits=None), details.id, hydrated_at, credits)


class StubMovieDetails:
    """Movie details factory: `visible` holds the movies on the guest's timeline.

    A plain MovieDetails is stored with `hydrated_at` as its credits stamp.
    """

    def __init__(
        self, visible: dict[int, MovieDetails | StoredMovie] | None = None
    ) -> None:
        self.visible = visible if visible is not None else {}
        self.hydrated_at: datetime | None = None
        self.calls: list[tuple[int, bool]] = []
        self.profiles: list[UUID] = []
        self.opened = 0
        self.error: Exception | None = None

    def __call__(self) -> "StubMovieDetailsTransaction":
        self.opened += 1
        return StubMovieDetailsTransaction(self)

    async def read(
        self, profile_id: UUID, movie_id: int, *, with_credits: bool
    ) -> StoredMovie | None:
        self.calls.append((movie_id, with_credits))
        self.profiles.append(profile_id)
        if self.error is not None:
            raise self.error
        movie = self.visible.get(movie_id)
        if movie is None:
            return None
        if isinstance(movie, MovieDetails):
            movie = stored_movie(movie, self.hydrated_at)
        return movie if with_credits else replace(movie, credits=None)


class StubMovieDetailsTransaction:
    def __init__(self, store: StubMovieDetails) -> None:
        self.movie_details: MovieDetailsRepository = store

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.rollback()

    async def commit(self) -> None:
        raise AssertionError("movie details reads must not commit")

    async def rollback(self) -> None:
        pass
