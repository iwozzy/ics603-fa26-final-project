import httpx

from lumiere.domain.errors import SearchFailed
from tests.api.conftest import Api
from tests.fakes.search import sample_person
from tests.fakes.watchlist import sample_movie


async def bootstrap(api: Api) -> None:
    assert (await api.client.post("/api/v1/guest-session")).status_code == 200
    profiles = {identity.profile_id for identity in api.access.tokens.values()}
    api.following.profiles.update(profiles)
    api.watchlist.profiles.update(profiles)
    api.following.people[4139] = sample_person(4139, known_for=("Alien",))
    api.watchlist.movies[1] = sample_movie(1)


def assert_failure(response: httpx.Response) -> None:
    assert response.status_code == 500
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"


async def test_empty_profile_exact_shape(api: Api) -> None:
    await bootstrap(api)
    response = await api.client.get("/api/v1/profile")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "following": {"people": [], "limit": 50},
        "watchlist": {"movies": [], "limit": 100},
    }
    assert (
        not api.catalog.queries
        and not api.movies.queries
        and api.admission.admissions == 0
    )


async def test_populated_profile_returns_both_lists(api: Api) -> None:
    await bootstrap(api)
    assert (
        await api.client.post(
            "/api/v1/following", json={"provider": "tmdb", "provider_id": 4139}
        )
    ).status_code == 200
    assert (
        await api.client.post(
            "/api/v1/watchlist",
            json={"provider": "tmdb", "provider_id": 1, "seen": True},
        )
    ).status_code == 200
    response = await api.client.get("/api/v1/profile")
    assert response.json() == {
        "following": {
            "limit": 50,
            "people": [
                {
                    "id": 4139,
                    "provider": "tmdb",
                    "provider_id": 4139,
                    "name": "Tom",
                    "known_for_department": None,
                    "profile_image_url": None,
                    "known_for": ["Alien"],
                }
            ],
        },
        "watchlist": {
            "limit": 100,
            "movies": [
                {
                    "id": 1,
                    "provider": "tmdb",
                    "provider_id": 1,
                    "title": "Movie 1",
                    "release_date": "2013-01-01",
                    "poster_image_url": None,
                    "overview": None,
                    "seen": True,
                }
            ],
        },
    }


async def test_profile_carries_application_ids(api: Api) -> None:
    await bootstrap(api)
    api.following.people[17] = sample_person(9001, name="Brad")
    api.watchlist.movies[550] = sample_movie(7001)
    assert (
        await api.client.post(
            "/api/v1/following", json={"provider": "tmdb", "provider_id": 9001}
        )
    ).status_code == 200
    assert (
        await api.client.post(
            "/api/v1/watchlist",
            json={"provider": "tmdb", "provider_id": 7001, "seen": False},
        )
    ).status_code == 200
    body = (await api.client.get("/api/v1/profile")).json()
    assert body["following"]["people"][0]["id"] == 17
    assert body["watchlist"]["movies"][0]["id"] == 550


async def test_storage_failure_is_empty_500(api: Api) -> None:
    await bootstrap(api)
    api.profile.error = SearchFailed("storage")
    assert_failure(await api.client.get("/api/v1/profile"))


async def test_unknown_guest_is_empty_500(api: Api) -> None:
    assert_failure(await api.client.get("/api/v1/profile"))


async def test_following_get_is_unchanged(api: Api) -> None:
    await bootstrap(api)
    assert (
        await api.client.post(
            "/api/v1/following", json={"provider": "tmdb", "provider_id": 4139}
        )
    ).status_code == 200
    response = await api.client.get("/api/v1/following")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert set(response.json()) == {"people", "limit"}
    assert response.json()["limit"] == 50 and len(response.json()["people"]) == 1
