from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response

from lumiere.adapters.inbound.http.context import (
    COOKIE_NAME,
    check_origin,
    quota_ip_key,
)
from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.inbound.http.schemas.watchlist import (
    RemoveMovieRequest,
    SaveMovieRequest,
    WatchlistResponse,
)
from lumiere.domain.watchlist import MovieIdentity, WatchlistSnapshot


def watchlist_router(services: HttpServices) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/api/v1/watchlist",
        operation_id="saveMovie",
        response_model=WatchlistResponse,
        responses={500: {"description": "Watchlist failed"}},
    )
    async def save_movie(
        body: SaveMovieRequest, request: Request, response: Response
    ) -> WatchlistSnapshot:
        check_origin(request, services)
        context = await services.guests.resolve(
            request.cookies.get(COOKIE_NAME),
            quota_ip_key(request, services),
            datetime.now(UTC),
        )
        result = await services.save_movie.execute(
            MovieIdentity(body.provider, body.provider_id), body.seen, context
        )
        response.headers["Cache-Control"] = "no-store"
        return result

    @router.delete(
        "/api/v1/watchlist",
        operation_id="removeMovie",
        status_code=204,
        response_class=Response,
        responses={500: {"description": "Watchlist failed"}},
    )
    async def remove_movie(body: RemoveMovieRequest, request: Request) -> Response:
        check_origin(request, services)
        context = await services.guests.resolve(
            request.cookies.get(COOKIE_NAME),
            quota_ip_key(request, services),
            datetime.now(UTC),
        )
        await services.remove_movie.execute(
            MovieIdentity(body.provider, body.provider_id), context
        )
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @router.patch(
        "/api/v1/watchlist",
        operation_id="setMovieSeen",
        status_code=204,
        response_class=Response,
        responses={500: {"description": "Watchlist failed"}},
    )
    async def set_movie_seen(body: SaveMovieRequest, request: Request) -> Response:
        check_origin(request, services)
        context = await services.guests.resolve(
            request.cookies.get(COOKIE_NAME),
            quota_ip_key(request, services),
            datetime.now(UTC),
        )
        await services.set_movie_seen.execute(
            MovieIdentity(body.provider, body.provider_id), body.seen, context
        )
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return router
