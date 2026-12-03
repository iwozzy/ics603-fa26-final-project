import asyncio
from collections.abc import Callable

import httpx
from pydantic import ValidationError

from lumiere.adapters.outbound.clients.tmdb_movies.dto import Envelope, MovieDTO
from lumiere.adapters.outbound.clients.tmdb_movies.mapper import map_movie
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_search import MovieSearchCandidate


class TMDBMovieCatalog:
    def __init__(
        self,
        client: httpx.AsyncClient,
        max_bytes: int = 1048576,
        report: Callable[[int, int], None] | None = None,
    ) -> None:
        self.client = client
        self.max_bytes = max_bytes
        self.report = report

    async def search_first_page(self, query: str) -> tuple[MovieSearchCandidate, ...]:
        try:
            async with asyncio.timeout(5):
                async with self.client.stream(
                    "GET", "/3/search/movie", params={"query": query}
                ) as response:
                    response.raise_for_status()
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > self.max_bytes:
                            raise SearchFailed("provider_oversize")
            envelope = Envelope.model_validate_json(bytes(data))
        except (httpx.HTTPError, ValidationError, TimeoutError, ValueError):
            raise SearchFailed("provider_response") from None
        movies: list[MovieSearchCandidate] = []
        for raw in envelope.results:
            try:
                movie = map_movie(MovieDTO.model_validate(raw))
            except ValidationError:
                continue
            if movie is not None:
                movies.append(movie)
        if self.report:
            try:
                self.report(min(len(movies), 7), len(envelope.results) - len(movies))
            except Exception:  # noqa: BLE001, S110 — diagnostics cannot fail catalog mapping
                pass
        return tuple(movies)
