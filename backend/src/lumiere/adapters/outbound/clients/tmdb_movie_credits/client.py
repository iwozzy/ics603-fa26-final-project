import asyncio
from collections.abc import Callable

import httpx
from pydantic import ValidationError

from lumiere.adapters.outbound.clients.tmdb_filmography.response_body import read_body
from lumiere.adapters.outbound.clients.tmdb_filmography.retry_after import (
    parse_retry_after,
)
from lumiere.adapters.outbound.clients.tmdb_movie_credits.dto import MovieDetailsDTO
from lumiere.adapters.outbound.clients.tmdb_movie_credits.mapper import (
    map_movie_credits,
)
from lumiere.application.ports.clock import Clock
from lumiere.domain.errors import HydrationFailed, HydrationThrottled
from lumiere.domain.movie_credits import HydratedMovie


class TMDBMovieCreditsCatalog:
    def __init__(
        self,
        client: httpx.AsyncClient,
        clock: Clock,
        *,
        on_throttle: Callable[[HydrationThrottled], None],
        max_bytes: int = 10 * 1024 * 1024,
    ) -> None:
        self.client = client
        self.clock = clock
        self.on_throttle = on_throttle
        self.max_bytes = max_bytes

    async def fetch(self, provider_id: int) -> HydratedMovie:
        try:
            async with asyncio.timeout(5):
                async with self.client.stream(
                    "GET",
                    f"/3/movie/{provider_id}",
                    params={"append_to_response": "credits"},
                    headers={"Accept-Encoding": "gzip, identity"},
                    follow_redirects=False,
                ) as response:
                    if response.status_code == 429:
                        delay = parse_retry_after(
                            response.headers.get("Retry-After"), self.clock.now()
                        )
                        error = HydrationThrottled(delay)
                        self.on_throttle(error)
                        raise error
                    if response.status_code == 404:
                        raise HydrationFailed("provider_not_found")
                    if not response.is_success:
                        raise HydrationFailed(
                            "provider_status", retryable=response.is_server_error
                        )
                    body = await read_body(response, self.max_bytes)
            dto = MovieDetailsDTO.model_validate_json(body)
        except (httpx.TransportError, TimeoutError):
            raise HydrationFailed("provider_transport", retryable=True) from None
        except (httpx.DecodingError, ValidationError):
            raise HydrationFailed("provider_response") from None
        return map_movie_credits(dto, provider_id)
