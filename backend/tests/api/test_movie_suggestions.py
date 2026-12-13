import asyncio

import httpx
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from lumiere.adapters.inbound.http.errors import FailureBoundary
from lumiere.main import create_app
from tests.api.conftest import Api
from tests.fakes.movie_search import sample_movie

PATH = "/api/v1/movies/suggestions"


def assert_blank_failure(response: httpx.Response) -> None:
    assert response.status_code == 500
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"


async def test_returns_movies_no_store(api: Api) -> None:
    api.suggester.titles = ("Whiplash", "Parasite")
    api.movies.pages = {
        "Whiplash": (sample_movie(1, title="Whiplash"),),
        "Parasite": (sample_movie(2, title="Parasite"),),
    }
    await api.client.post("/api/v1/guest-session")
    response = await api.client.post(PATH)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert set(body) == {"movies"}
    assert [(m["provider_id"], m["title"]) for m in body["movies"]] == [
        (1, "Whiplash"),
        (2, "Parasite"),
    ]
    assert set(body["movies"][0]) == {
        "provider",
        "provider_id",
        "title",
        "release_date",
        "poster_image_url",
        "overview",
    }
    assert api.suggester.prompts == ['{"following":[],"watchlist":[],"seen":[]}']
    assert api.admission.budgets[0] == "llm_provider"


async def test_empty_list_is_200(api: Api) -> None:
    api.movies.movies = ()
    api.suggester.titles = ("Nothing Matches",)
    await api.client.post("/api/v1/guest-session")
    response = await api.client.post(PATH)
    assert response.status_code == 200
    assert response.json() == {"movies": []}
    assert response.headers["cache-control"] == "no-store"


async def test_failure_is_empty_500_no_store(api: Api) -> None:
    api.suggester.error = RuntimeError("private model detail")
    await api.client.post("/api/v1/guest-session")
    assert_blank_failure(await api.client.post(PATH))


async def test_cross_origin_is_500(api: Api) -> None:
    await api.client.post("/api/v1/guest-session")
    for headers in ({"origin": "https://evil.test"}, {"sec-fetch-site": "cross-site"}):
        assert_blank_failure(await api.client.post(PATH, headers=headers))
    assert api.suggester.prompts == []
    assert api.admission.budgets == []


async def test_missing_cookie_is_500(api: Api) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(api.services)),
        base_url="https://app.test",
    ) as other:
        assert_blank_failure(await other.post(PATH))
    assert api.suggester.prompts == []


async def test_suggestions_path_gets_35s_deadline() -> None:
    async def slow(scope: Scope, receive: Receive, send: Send) -> None:
        await asyncio.sleep(0.1)
        await Response()(scope, receive, send)

    def scope(method: str, path: str) -> Scope:
        return {"type": "http", "method": method, "path": path, "query_string": b""}

    defaults = FailureBoundary(slow)
    assert defaults._deadline_for(scope("POST", PATH)) == 35
    assert defaults._deadline_for(scope("GET", "/api/v1/movies/42")) == 7

    boundary = FailureBoundary(slow, deadline=0.02, suggestion_deadline=0.5)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=boundary), base_url="https://app.test"
    ) as client:
        assert (await client.post(PATH)).status_code == 200
        assert (await client.get("/api/v1/movies/42")).status_code == 500


async def test_get_on_suggestions_is_not_details(api: Api) -> None:
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get(PATH)
    assert response.status_code == 500
    assert response.content == b""
    assert api.movie_details.calls == []
    assert api.suggester.prompts == []
