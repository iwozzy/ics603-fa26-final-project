from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from lumiere.adapters.inbound.http.context import COOKIE_NAME, quota_ip_key
from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.inbound.http.schemas.movies import SearchMoviesResponse
from lumiere.domain.movie_search import SearchMoviesResult
from lumiere.domain.search import normalize_query


def movies_router(services: HttpServices) -> APIRouter:
    router = APIRouter()

    @router.get(
        "/api/v1/movies/search",
        operation_id="searchMovies",
        response_model=SearchMoviesResponse,
        responses={500: {"description": "Search failed"}},
    )
    async def search(
        request: Request, response: Response, query: Annotated[str, Query()]
    ) -> SearchMoviesResult:
        normalized = normalize_query(query)
        context = await services.guests.resolve(
            request.cookies.get(COOKIE_NAME),
            quota_ip_key(request, services),
            datetime.now(UTC),
        )
        result = await services.search_movies.execute(normalized, context)
        response.headers["Cache-Control"] = (
            f"private, max-age={services.search_cache_max_age_seconds}"
        )
        return result

    return router
