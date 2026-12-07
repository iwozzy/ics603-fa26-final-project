from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from lumiere.adapters.inbound.http.context import COOKIE_NAME, quota_ip_key
from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.inbound.http.schemas.movies import (
    SearchMoviesResponse,
    note_response,
)
from lumiere.domain.movie_search import SearchMoviesResult
from lumiere.domain.search import is_note_query, normalize_movie_query


def movies_router(services: HttpServices) -> APIRouter:
    router = APIRouter()

    @router.get(
        "/api/v1/movies/search",
        operation_id="searchMovies",
        response_model=SearchMoviesResponse,
        # Typed results never set extracted_titles, so it is omitted for them;
        # every other field is always set and still serializes nulls.
        response_model_exclude_unset=True,
        responses={500: {"description": "Search failed"}},
    )
    async def search(
        request: Request, response: Response, query: Annotated[str, Query()]
    ) -> SearchMoviesResult | SearchMoviesResponse:
        normalized = normalize_movie_query(query)
        context = await services.guests.resolve(
            request.cookies.get(COOKIE_NAME),
            quota_ip_key(request, services),
            datetime.now(UTC),
        )
        # Pasted notes go to title extraction and validation; typed titles search directly.
        cacheable = True
        if is_note_query(normalized):
            note = await services.search_movie_extract.execute(normalized, context)
            # A transient drop-out must not pin a partial result in the browser cache.
            cacheable = note.complete
            result: SearchMoviesResult | SearchMoviesResponse = note_response(note)
        else:
            result = await services.search_movies.execute(normalized, context)
        response.headers["Cache-Control"] = (
            f"private, max-age={services.search_cache_max_age_seconds}"
            if cacheable
            else "no-store"
        )
        return result

    return router
