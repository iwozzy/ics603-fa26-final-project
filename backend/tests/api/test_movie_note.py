from datetime import date

import pytest

from lumiere.domain.errors import SearchFailed
from tests.api.conftest import Api
from tests.fakes.movie_search import sample_movie

NOTE = "> movies ive seen - the truman show - whiplash — sooo stressful - parasite"


async def test_note_query_returns_validated_rows(api: Api) -> None:
    titles = tuple(f"Title {i}" for i in range(25))
    api.extractor.titles = titles
    api.movies.pages = {
        title: (
            sample_movie(i + 1, title=title, release_date=date(2000 + i, 1, 2)),
            sample_movie(500 + i),
        )
        for i, title in enumerate(titles)
    }
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get("/api/v1/movies/search", params={"query": NOTE})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, max-age=300"
    assert "set-cookie" not in response.headers
    body = response.json()
    assert body["query"] == NOTE
    movies = body["movies"]
    assert [movie["title"] for movie in movies] == [f"Title {i}" for i in range(7)]
    assert [movie["provider_id"] for movie in movies] == list(range(1, 8))
    assert all(movie["provider"] == "tmdb" for movie in movies)
    assert movies[0]["release_date"] == "2000-01-02"
    assert body["extracted_titles"] == [f"Title {i}" for i in range(20)]
    assert len(api.movies_queue.batches) == 1
    assert [m.provider_id for m in api.movies_queue.batches[0]] == list(range(1, 8))
    assert api.admission.budgets == ["llm_provider"] + ["people_provider"] * 7


async def test_degraded_note_result_is_not_cached(api: Api) -> None:
    # A transient title failure must not pin a partial result in the browser cache.
    api.extractor.titles = ("Whiplash", "Parasite")
    api.movies.pages = {"Whiplash": (sample_movie(1, title="Whiplash"),)}
    api.movies.errors = {"Parasite": RuntimeError("synthetic")}
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get("/api/v1/movies/search", params={"query": NOTE})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert [movie["title"] for movie in body["movies"]] == ["Whiplash"]
    assert body["extracted_titles"] == ["Whiplash", "Parasite"]
    assert "complete" not in body


async def test_note_result_with_only_misses_stays_cacheable(api: Api) -> None:
    api.extractor.titles = ("Whiplash", "Unknown")
    api.movies.pages = {"Whiplash": (sample_movie(1, title="Whiplash"),)}
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get("/api/v1/movies/search", params={"query": NOTE})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, max-age=300"


async def test_typed_search_omits_extracted_titles(api: Api) -> None:
    api.movies.movies = (sample_movie(release_date=None),)
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get(
        "/api/v1/movies/search", params={"query": "About Time"}
    )
    assert response.status_code == 200
    body = response.json()
    assert "extracted_titles" not in body
    assert body["movies"][0]["release_date"] is None
    assert body["movies"][0]["overview"] is None


@pytest.mark.parametrize(
    ("query", "note"),
    [("a" * 30, False), ("a" * 31, True), ("🎬" * 30, False), ("🎬" * 31, True)],
)
async def test_threshold_routes(api: Api, query: str, note: bool) -> None:
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get(
        "/api/v1/movies/search", params={"query": f"  {query} "}
    )
    assert response.status_code == 200
    if note:
        assert api.extractor.notes == [query]
        assert api.movies.queries == []  # the fake extracts no titles
        assert api.admission.budgets == ["llm_provider"]
        assert response.json()["extracted_titles"] == []
    else:
        assert api.extractor.notes == []
        assert api.movies.queries == [query]
        assert api.admission.budgets == ["people_provider"]


async def test_typed_search_still_returns_at_most_seven_and_persists(api: Api) -> None:
    api.movies.movies = tuple(sample_movie(i + 1) for i in range(10))
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get(
        "/api/v1/movies/search", params={"query": "About Time"}
    )
    assert response.status_code == 200
    movies = response.json()["movies"]
    assert [movie["provider_id"] for movie in movies] == list(range(1, 8))
    assert all(movie["provider"] == "tmdb" for movie in movies)
    assert len(api.movies_queue.batches) == 1
    assert api.extractor.notes == []


async def test_empty_extraction_is_empty_200(api: Api) -> None:
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get("/api/v1/movies/search", params={"query": NOTE})
    assert response.status_code == 200
    assert response.json() == {"query": NOTE, "movies": [], "extracted_titles": []}


@pytest.mark.parametrize(
    "error", [RuntimeError("synthetic"), TimeoutError(), SearchFailed("provider")]
)
async def test_note_failure_is_empty_500(api: Api, error: Exception) -> None:
    api.extractor.error = error
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get("/api/v1/movies/search", params={"query": NOTE})
    assert response.status_code == 500
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    assert api.admission.admissions == 1
    assert api.movies_queue.batches == []


async def test_note_quota_is_empty_500_without_extraction(api: Api) -> None:
    api.admission.error = SearchFailed("quota")
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get("/api/v1/movies/search", params={"query": NOTE})
    assert response.status_code == 500
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    assert api.extractor.notes == []


async def test_2000_code_point_multibyte_note_is_accepted(api: Api) -> None:
    api.extractor.titles = ("Whiplash",)
    await api.client.post("/api/v1/guest-session")
    note = "—" * 2000
    response = await api.client.get("/api/v1/movies/search", params={"query": note})
    assert response.status_code == 200
    assert response.json()["query"] == note
    assert api.extractor.notes == [note]


async def test_note_query_over_2000_code_points_is_rejected(api: Api) -> None:
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get(
        "/api/v1/movies/search", params={"query": "é" * 2001}
    )
    assert response.status_code == 500
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    assert api.extractor.notes == []
    assert api.admission.admissions == 0


async def _status_through_slow_boundary(path: str, params: dict[str, str]) -> int:
    import asyncio

    import httpx
    from starlette.responses import Response
    from starlette.types import Receive, Scope, Send

    from lumiere.adapters.inbound.http.errors import FailureBoundary

    async def slow(scope: Scope, receive: Receive, send: Send) -> None:
        await asyncio.sleep(0.1)
        await Response()(scope, receive, send)

    boundary = FailureBoundary(slow, deadline=0.02, note_search_deadline=0.5)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=boundary), base_url="https://app.test"
    ) as client:
        # httpx drops a URL query string when given an empty params mapping.
        return (await client.get(path, params=params or None)).status_code


@pytest.mark.parametrize(
    ("query", "status"),
    [
        ("a" * 31, 200),
        ("a" * 30, 500),
        ("🎬" * 31, 200),
        ("🎬" * 30, 500),
        ("  " + "a" * 30 + "  ", 500),
        ("a b " * 8, 200),
        ("é" * 2000, 200),
        ("é" * 2001, 500),
    ],
)
async def test_note_search_gets_longer_deadline(query: str, status: int) -> None:
    assert (
        await _status_through_slow_boundary("/api/v1/movies/search", {"query": query})
        == status
    )


async def test_missing_query_keeps_short_deadline() -> None:
    assert await _status_through_slow_boundary("/api/v1/movies/search", {}) == 500


async def test_other_paths_keep_short_deadline() -> None:
    assert (
        await _status_through_slow_boundary(
            "/api/v1/people/search", {"query": "a" * 31}
        )
        == 500
    )


def test_runtime_image_accepts_large_note_request_heads() -> None:
    import shlex
    from pathlib import Path

    dockerfile = Path(__file__).resolve().parents[2] / "Dockerfile"
    [command] = [
        line for line in dockerfile.read_text().splitlines() if line.startswith("CMD")
    ]
    words = shlex.split(
        command.replace("CMD", "", 1).strip().strip("[]").replace(",", " ")
    )
    flag = words.index("--h11-max-incomplete-event-size")
    assert words[flag + 1] == "65536"


@pytest.mark.parametrize(
    ("query_string", "status"),
    [
        (f"query=Tom&query={'a' * 31}", 200),
        (f"query={'a' * 31}&query=Tom", 500),
        (f"query={'a' * 31}&query=", 500),
    ],
)
async def test_deadline_follows_the_query_value_fastapi_binds(
    query_string: str, status: int
) -> None:
    # FastAPI binds the last repeated value; the deadline must judge the same one.
    assert (
        await _status_through_slow_boundary(f"/api/v1/movies/search?{query_string}", {})
        == status
    )


async def test_router_binds_the_last_repeated_query(api: Api) -> None:
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get(f"/api/v1/movies/search?query=Tom&query={NOTE}")
    assert response.status_code == 200
    assert api.extractor.notes == [NOTE]
    assert api.movies.queries == []
