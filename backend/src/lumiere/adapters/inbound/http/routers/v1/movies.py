from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, File, Path, Query, Request, Response, UploadFile

from lumiere.adapters.inbound.http.context import (
    COOKIE_NAME,
    check_origin,
    quota_ip_key,
)
from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.inbound.http.schemas.movie_details import MovieDetailsResponse
from lumiere.adapters.inbound.http.schemas.movies import (
    SearchMoviesResponse,
    SuggestMoviesResponse,
    note_response,
)
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_photo import (
    MAX_PHOTO_BYTES,
    MEDIA_TYPES,
    MoviePhoto,
    detect_image_format,
)
from lumiere.domain.movie_search import SearchMoviesResult
from lumiere.domain.search import is_note_query, normalize_movie_query
from lumiere.domain.timeline import MAX_MOVIE_ID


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

    @router.post(
        "/api/v1/movies/search",
        operation_id="searchMoviesByPhoto",
        response_model=SearchMoviesResponse,
        # Photo results leave query unset, so it is omitted.
        response_model_exclude_unset=True,
        responses={
            413: {"description": "Image too large"},
            500: {"description": "Search failed"},
        },
    )
    async def search_photo(
        request: Request, response: Response, image: Annotated[UploadFile, File()]
    ) -> SearchMoviesResponse | Response:
        check_origin(request, services)
        context = await services.guests.resolve(
            request.cookies.get(COOKIE_NAME),
            quota_ip_key(request, services),
            datetime.now(UTC),
        )
        data = await image.read(MAX_PHOTO_BYTES + 1)
        request.state.image_bytes = len(data)
        if len(data) > MAX_PHOTO_BYTES:
            request.state.failure_category = "payload_too_large"
            return Response(status_code=413, headers={"Cache-Control": "no-store"})
        image_format = detect_image_format(data)
        request.state.image_format = image_format or "unsupported"
        if image_format is None:
            raise SearchFailed("invalid_query")
        result = await services.search_movie_extract.execute(
            MoviePhoto(data, MEDIA_TYPES[image_format]), context
        )
        # Photo results are never cached by the browser.
        response.headers["Cache-Control"] = "no-store"
        return note_response(result)

    @router.post(
        "/api/v1/movies/suggestions",
        operation_id="suggestMovies",
        response_model=SuggestMoviesResponse,
        responses={500: {"description": "Suggestions failed"}},
    )
    async def suggest(request: Request, response: Response) -> SuggestMoviesResponse:
        # The server reads the guest's follows and watchlist; the request has no body.
        check_origin(request, services)
        context = await services.guests.resolve(
            request.cookies.get(COOKIE_NAME),
            quota_ip_key(request, services),
            datetime.now(UTC),
        )
        result = await services.suggest_movies.execute(context)
        response.headers["Cache-Control"] = "no-store"
        return SuggestMoviesResponse.from_result(result)

    # Registered after the search and suggestion routes so neither path ever
    # parses as a movie id.
    @router.get(
        "/api/v1/movies/{movie_id}",
        operation_id="getMovieDetails",
        response_model=MovieDetailsResponse,
        response_model_exclude_unset=True,
        responses={500: {"description": "Movie details failed"}},
    )
    async def movie_details(
        request: Request,
        response: Response,
        movie_id: Annotated[int, Path(ge=1, le=MAX_MOVIE_ID)],
        include: Annotated[Literal["credits"] | None, Query()] = None,
    ) -> MovieDetailsResponse:
        context = await services.guests.resolve(
            request.cookies.get(COOKIE_NAME),
            quota_ip_key(request, services),
            datetime.now(UTC),
        )
        read = await services.get_movie_details.execute(
            movie_id, include == "credits", context
        )
        # A fallback is not pinned in the browser for five minutes.
        response.headers["Cache-Control"] = (
            "private, max-age=300" if read.cacheable else "no-store"
        )
        request.state.credits_source = read.source
        if read.fallback is not None:
            request.state.credits_fallback = read.fallback
        return MovieDetailsResponse.from_details(read.details)

    return router
