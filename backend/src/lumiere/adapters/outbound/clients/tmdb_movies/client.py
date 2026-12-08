import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from typing import NoReturn

import httpx
from pydantic import ValidationError

from lumiere.adapters.outbound.clients.tmdb_filmography.retry_after import (
    parse_retry_after,
)
from lumiere.adapters.outbound.clients.tmdb_movies.dto import Envelope, MovieDTO
from lumiere.adapters.outbound.clients.tmdb_movies.mapper import map_movie
from lumiere.application.ports.clock import Clock
from lumiere.domain.errors import ProviderThrottled, SearchFailed, SearchThrottled
from lumiere.domain.movie_search import MovieSearchCandidate


class TMDBMovieCatalog:
    def __init__(
        self,
        client: httpx.AsyncClient,
        max_bytes: int = 1048576,
        report: Callable[[int, int], None] | None = None,
        *,
        clock: Clock | None = None,
        on_throttle: Callable[[ProviderThrottled], None] | None = None,
    ) -> None:
        self.clock = clock
        self.on_throttle = on_throttle
        self.client = client
        self.max_bytes = max_bytes
        self.report = report

    def _throttled(self, retry_after: str | None) -> NoReturn:
        now = self.clock.now() if self.clock else datetime.now(UTC)
        error = SearchThrottled(parse_retry_after(retry_after, now))
        if self.on_throttle:
            self.on_throttle(error)
        raise error

    async def search_first_page(self, query: str) -> tuple[MovieSearchCandidate, ...]:
        try:
            async with asyncio.timeout(5):
                async with self.client.stream(
                    "GET", "/3/search/movie", params={"query": query}
                ) as response:
                    if response.status_code == 429:
                        self._throttled(response.headers.get("Retry-After"))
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
