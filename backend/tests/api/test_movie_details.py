from dataclasses import replace
from datetime import date

import httpx
import pytest

from lumiere.domain.errors import HydrationFailed
from lumiere.domain.movie_details import MovieCredit, MovieDetails
from tests.api.conftest import Api
from tests.fakes.movie_credits import hydrated_movie

DETAILS = MovieDetails(
    id=550,
    title="Bullet Train",
    overview="Assassins on a train.",
    poster_image_url="https://image.tmdb.org/t/p/w500/x.jpg",
    release_date=date(2022, 8, 3),
    credits=(
        MovieCredit(
            id=17,
            provider="tmdb",
            provider_id=287,
            name="Brad Pitt",
            profile_image_url=None,
            credit_type="cast",
            credit_character="Ladybug",
            credit_order=0,
            credit_department="Acting",
            credit_job=None,
        ),
    ),
)
MOVIE_FIELDS = {
    "id": 550,
    "title": "Bullet Train",
    "overview": "Assassins on a train.",
    "poster_image_url": "https://image.tmdb.org/t/p/w500/x.jpg",
    "release_date": "2022-08-03",
}


def assert_failure(response: httpx.Response) -> None:
    assert response.status_code == 500
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"


async def bootstrap(api: Api) -> None:
    assert (await api.client.post("/api/v1/guest-session")).status_code == 200
    api.movie_details.visible[550] = DETAILS


async def test_details_with_credits(api: Api) -> None:
    await bootstrap(api)
    response = await api.client.get("/api/v1/movies/550?include=credits")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, max-age=300"
    assert response.json() == {
        **MOVIE_FIELDS,
        "credits": [
            {
                "id": 17,
                "provider": "tmdb",
                "provider_id": 287,
                "name": "Brad Pitt",
                "profile_image_url": None,
                "credit_type": "cast",
                "credit_character": "Ladybug",
                "credit_order": 0,
                "credit_department": "Acting",
                "credit_job": None,
            }
        ],
    }
    assert api.movie_details.calls == [(550, True)]


async def test_credit_carries_provider_identity(api: Api) -> None:
    await bootstrap(api)
    response = await api.client.get("/api/v1/movies/550?include=credits")
    credit = response.json()["credits"][0]
    assert (credit["id"], credit["provider"], credit["provider_id"]) == (
        17,
        "tmdb",
        287,
    )


async def test_credit_without_application_id_serialises_null_id(api: Api) -> None:
    await bootstrap(api)
    assert DETAILS.credits is not None
    api.movie_details.visible[550] = replace(
        DETAILS, credits=(replace(DETAILS.credits[0], id=None),)
    )
    response = await api.client.get("/api/v1/movies/550?include=credits")
    assert response.status_code == 200
    credit = response.json()["credits"][0]
    assert credit["id"] is None
    assert (credit["provider"], credit["provider_id"]) == ("tmdb", 287)


async def test_details_without_include_omit_credits(api: Api) -> None:
    await bootstrap(api)
    response = await api.client.get("/api/v1/movies/550")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, max-age=300"
    assert response.json() == MOVIE_FIELDS
    assert api.movie_details.calls == [(550, False)]


async def test_hidden_and_unknown_movies_fail_identically(api: Api) -> None:
    await bootstrap(api)
    # The stub holds only movies on this guest's timeline: 551 is unknown or
    # hidden, which the endpoint must not distinguish.
    responses = [
        await api.client.get("/api/v1/movies/551?include=credits"),
        await api.client.get("/api/v1/movies/551"),
    ]
    for response in responses:
        assert_failure(response)
    assert {r.content for r in responses} == {b""}
    assert {tuple(sorted(r.headers.items())) for r in responses}.__len__() == 1


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/movies/0",
        "/api/v1/movies/-1",
        "/api/v1/movies/abc",
        "/api/v1/movies/9007199254740992",
        "/api/v1/movies/550?include=cast",
        "/api/v1/movies/550?include=",
    ],
)
async def test_invalid_input_is_bare_500(api: Api, path: str) -> None:
    await bootstrap(api)
    assert_failure(await api.client.get(path))
    assert api.movie_details.calls == []


async def test_search_route_still_wins_over_movie_id(api: Api) -> None:
    await bootstrap(api)
    response = await api.client.get("/api/v1/movies/search?query=Alien")
    assert response.status_code == 200
    assert api.movie_details.calls == []
    # A search without its query fails as search, never as a movie id.
    assert_failure(await api.client.get("/api/v1/movies/search"))
    assert api.movie_details.calls == []


async def test_details_resolve_the_guest(api: Api) -> None:
    await bootstrap(api)
    profile_id = next(iter(api.access.tokens.values())).profile_id
    assert (await api.client.get("/api/v1/movies/550")).status_code == 200
    assert api.movie_details.profiles == [profile_id]


async def test_missing_guest_is_bare_500_without_reading(api: Api) -> None:
    api.movie_details.visible[550] = DETAILS
    assert_failure(await api.client.get("/api/v1/movies/550?include=credits"))
    assert api.movie_details.calls == []


async def test_stored_read_is_cached_privately(api: Api) -> None:
    await bootstrap(api)
    response = await api.client.get("/api/v1/movies/550?include=credits")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, max-age=300"
    assert api.movie_credits.calls == []


async def test_provider_read_is_cached_privately(api: Api) -> None:
    await bootstrap(api)
    api.movie_details.hydrated_at = None
    response = await api.client.get("/api/v1/movies/550?include=credits")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, max-age=300"
    # The stored credit, then TMDB's new one for a person we don't store.
    assert [c["provider_id"] for c in response.json()["credits"]] == [287, 5500]
    assert response.json()["credits"][1]["id"] is None
    assert api.movie_credits.calls == [(550, 0.0)]
    assert api.movie_credits_queue.entries == [(hydrated_movie(550),)]


async def test_fallback_is_not_stored(api: Api) -> None:
    await bootstrap(api)
    api.movie_details.hydrated_at = None
    api.movie_credits.always[550] = HydrationFailed("provider_status")
    response = await api.client.get("/api/v1/movies/550?include=credits")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert [c["provider_id"] for c in response.json()["credits"]] == [287]
    assert api.movie_credits_queue.entries == []
