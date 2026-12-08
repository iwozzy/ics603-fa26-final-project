from datetime import date

import httpx
import pytest

from lumiere.domain.errors import SearchFailed
from tests.api.conftest import Api
from tests.fakes.movie_search import sample_movie


@pytest.mark.parametrize("empty", [False, True])
@pytest.mark.parametrize("seconds", [10, 10001])
async def test_movie_response_contract_and_headers(
    api: Api, empty: bool, seconds: int
) -> None:
    from dataclasses import replace

    from lumiere.main import create_app

    if empty:
        api.movies.movies = ()
    app = create_app(replace(api.services, search_cache_max_age_seconds=seconds))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://app.test"
    ) as client:
        await client.post("/api/v1/guest-session")
        response = await client.get("/api/v1/movies/search?query=Tom")
    assert response.status_code == 200
    assert response.headers["cache-control"] == f"private, max-age={seconds}"
    assert "cookie" not in response.headers.get("vary", "").lower()
    assert "set-cookie" not in response.headers
    if empty:
        assert response.json()["movies"] == []


@pytest.mark.parametrize("empty", [False, True])
async def test_success_and_empty_success_headers(api: Api, empty: bool) -> None:
    await api.client.post("/api/v1/guest-session")
    if empty:
        api.movies.movies = ()
    response = await api.client.get("/api/v1/movies/search", params={"query": " Tom "})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, max-age=300"
    assert "cookie" not in response.headers.get("vary", "").lower()
    assert "set-cookie" not in response.headers
    assert set(response.json()) == {"query", "movies"}
    assert response.json()["query"] == "Tom"
    if empty:
        assert response.json()["movies"] == []
    else:
        assert set(response.json()["movies"][0]) == {
            "provider",
            "provider_id",
            "title",
            "release_date",
            "poster_image_url",
            "overview",
        }


@pytest.mark.parametrize(
    ("released", "expected"), [(date(2013, 11, 8), "2013-11-08"), (None, None)]
)
async def test_movie_release_date_replaces_year(
    api: Api, released: date | None, expected: str | None
) -> None:
    await api.client.post("/api/v1/guest-session")
    api.movies.movies = (sample_movie(release_date=released),)
    movie = (
        await api.client.get("/api/v1/movies/search", params={"query": "Tom"})
    ).json()["movies"][0]
    assert movie["release_date"] == expected
    assert "release_year" not in movie


@pytest.mark.parametrize(
    "kind",
    [
        "missing",
        "blank",
        "long",
        "session",
        "quota",
        "storage",
        "provider",
        "timeout",
        "unhandled",
    ],
)
async def test_movie_failures_are_empty_uncached_500(api: Api, kind: str) -> None:
    if kind != "session":
        await api.client.post("/api/v1/guest-session")
    if kind in ("quota", "storage"):
        api.admission.error = SearchFailed(kind)
    if kind in ("provider", "timeout", "unhandled"):
        api.movies.error = {
            "provider": SearchFailed("provider"),
            "timeout": TimeoutError(),
            "unhandled": RuntimeError("synthetic"),
        }[kind]
    query = {"missing": None, "blank": "   ", "long": "😀" * 2001}.get(kind, "Tom")
    response = await api.client.get(
        "/api/v1/movies/search", params={"query": query} if query is not None else {}
    )
    assert response.status_code == 500
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    if kind not in ("provider", "timeout", "unhandled"):
        assert api.movies.queries == []


@pytest.mark.parametrize("title", ["", "\ufeff", " \ufeff \ufeff "])
async def test_invalid_output_is_empty_500(api: Api, title: str) -> None:

    await api.client.post("/api/v1/guest-session")
    api.movies.movies = (sample_movie(title=title),)
    response = await api.client.get("/api/v1/movies/search?query=Tom")
    assert response.status_code == 500
    assert response.content == b"" and response.headers["cache-control"] == "no-store"


async def test_movie_http_deadline_returns_while_cancelled_dependency_cleans_up() -> (
    None
):
    import asyncio
    from time import monotonic

    from starlette.responses import Response
    from starlette.types import Receive, Scope, Send

    from lumiere.adapters.inbound.http.errors import FailureBoundary

    cleaned = asyncio.Event()

    async def slow(scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await asyncio.sleep(0.2)
        except asyncio.CancelledError:
            await asyncio.sleep(0.1)
        await Response()(scope, receive, send)
        cleaned.set()

    boundary = FailureBoundary(slow, deadline=0.02)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=boundary), base_url="https://app.test"
    ) as client:
        start = monotonic()
        response = await client.get("/api/v1/movies/search?query=Tom")
        assert (
            response.status_code == 500
            and response.headers["cache-control"] == "no-store"
        )
        assert monotonic() - start < 0.15
        await asyncio.wait_for(cleaned.wait(), 1)
