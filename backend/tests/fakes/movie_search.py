from datetime import date

from lumiere.domain.movie_search import MovieSearchCandidate
from lumiere.domain.people import CatalogProvider


class FakeMovieCatalog:
    def __init__(self, movies: tuple[MovieSearchCandidate, ...] = (), error: BaseException | None = None) -> None:
        self.movies = movies
        self.error = error
        self.queries: list[str] = []

    async def search_first_page(self, query: str) -> tuple[MovieSearchCandidate, ...]:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return self.movies


def sample_movie(provider_id: int = 122906, *, title: str = "About Time", release_year: int | None = 2013, poster_image_url: str | None = None, overview: str | None = None, release_date: date | None = None, provider_poster_path: str | None = None) -> MovieSearchCandidate:
    return MovieSearchCandidate(CatalogProvider.TMDB, provider_id, title, release_year, poster_image_url, overview, release_date, provider_poster_path)
