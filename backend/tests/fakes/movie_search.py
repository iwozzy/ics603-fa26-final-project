import asyncio
from datetime import date
from types import TracebackType
from typing import Self

from lumiere.application.ports.movies import MoviesRepository
from lumiere.domain.movie_search import MovieSearchCandidate
from lumiere.domain.people import CatalogProvider


class FakeMovieCatalog:
    """Answers per query from ``pages``/``errors``, else ``movies``/``error``."""

    def __init__(
        self,
        movies: tuple[MovieSearchCandidate, ...] = (),
        error: BaseException | None = None,
        *,
        pages: dict[str, tuple[MovieSearchCandidate, ...]] | None = None,
        errors: dict[str, BaseException] | None = None,
    ) -> None:
        self.movies = movies
        self.error = error
        self.pages = pages or {}
        self.errors = errors or {}
        self.queries: list[str] = []

    async def search_first_page(self, query: str) -> tuple[MovieSearchCandidate, ...]:
        self.queries.append(query)
        error = self.errors.get(query, self.error)
        if error is not None:
            raise error
        return self.pages.get(query, self.movies)


def sample_movie(
    provider_id: int = 122906,
    *,
    title: str = "About Time",
    release_year: int | None = 2013,
    poster_image_url: str | None = None,
    overview: str | None = None,
    release_date: date | None = None,
    provider_poster_path: str | None = None,
) -> MovieSearchCandidate:
    return MovieSearchCandidate(
        CatalogProvider.TMDB,
        provider_id,
        title,
        release_year,
        poster_image_url,
        overview,
        release_date,
        provider_poster_path,
    )


class FakeMoviesQueue:
    def __init__(self, accepted: bool = True, error: Exception | None = None) -> None:
        self.accepted = accepted
        self.error = error
        self.batches: list[tuple[MovieSearchCandidate, ...]] = []

    def enqueue(self, movies: tuple[MovieSearchCandidate, ...]) -> bool:
        if self.error is not None:
            raise self.error
        self.batches.append(movies)
        return self.accepted


class ControlledMoviesPersistence:
    """Movie counterpart of ControlledPeoplePersistence, limited to what lifecycle tests use."""

    def __init__(self) -> None:
        self.batches: list[tuple[MovieSearchCandidate, ...]] = []
        self.active_session_tokens: set[object] = set()
        self.attempts = 0
        self.commits = 0
        self.entered: dict[int, asyncio.Event] = {}
        self.releases: dict[int, asyncio.Event] = {}

    def barrier(self, identifier: int) -> asyncio.Event:
        return self.releases.setdefault(identifier, asyncio.Event())

    def entry(self, identifier: int) -> asyncio.Event:
        return self.entered.setdefault(identifier, asyncio.Event())

    def __call__(self) -> "ControlledMoviesUow":
        self.attempts += 1
        return ControlledMoviesUow(self)


class ControlledMoviesUow:
    def __init__(self, store: ControlledMoviesPersistence) -> None:
        self.store = store
        self.movies: MoviesRepository = self
        self.token = object()

    async def __aenter__(self) -> Self:
        self.store.active_session_tokens.add(self.token)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.store.active_session_tokens.remove(self.token)

    async def upsert_batch(self, movies: tuple[MovieSearchCandidate, ...]) -> None:
        self.store.batches.append(movies)
        identifier = movies[0].provider_id
        self.store.entry(identifier).set()
        if identifier in self.store.releases:
            await self.store.releases[identifier].wait()

    async def commit(self) -> None:
        self.store.commits += 1

    async def rollback(self) -> None:
        return None
