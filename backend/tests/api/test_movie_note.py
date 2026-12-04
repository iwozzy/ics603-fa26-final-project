import pytest

from lumiere.domain.errors import SearchFailed
from tests.api.conftest import Api
from tests.fakes.movie_search import sample_movie

NOTE = "> movies ive seen - the truman show - whiplash — sooo stressful - parasite"
EMPTY_ROW_FIELDS: dict[str, None] = {
    "provider": None,
    "provider_id": None,
    "release_date": None,
    "poster_image_url": None,
    "overview": None,
}


async def test_note_query_returns_title_only_rows(api: Api) -> None:
    api.extractor.titles = tuple(f"Title {i}" for i in range(25))
    await api.client.post("/api/v1/guest-session")
    response = await api.client.get("/api/v1/movies/search", params={"query": NOTE})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, max-age=300"
    assert "set-cookie" not in response.headers
    body = response.json()
    assert body["query"] == NOTE
    movies = body["movies"]
    assert len(movies) == 20
    assert movies[0] == {"title": "Title 0", **EMPTY_ROW_FIELDS}
    assert movies[19]["title"] == "Title 19"
    assert api.movies.queries == []
    assert api.movies_queue.batches == []
    assert api.admission.budgets == ["llm_provider"]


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
        assert api.movies.queries == []
        assert api.admission.budgets == ["llm_provider"]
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
    assert response.json() == {"query": NOTE, "movies": []}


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
