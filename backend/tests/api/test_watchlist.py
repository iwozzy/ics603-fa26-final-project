import httpx
import pytest

from lumiere.application.use_cases.watchlist import GUEST_WATCHLIST_LIMIT
from lumiere.main import create_app
from tests.api.conftest import Api
from tests.fakes.watchlist import sample_movie

ABOUT_TIME = {
    "id": 1,
    "provider": "tmdb",
    "provider_id": 1,
    "title": "Movie 1",
    "release_date": "2013-01-01",
    "poster_image_url": None,
    "overview": None,
}


async def bootstrap(api: Api) -> None:
    assert (await api.client.post("/api/v1/guest-session")).status_code == 200
    api.watchlist.profiles.update(
        identity.profile_id for identity in api.access.tokens.values()
    )
    for i in range(1, GUEST_WATCHLIST_LIMIT + 2):
        api.watchlist.movies[i] = sample_movie(i)


def assert_failure(response: httpx.Response) -> None:
    assert response.status_code == 500
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"


async def test_add_returns_only_watchlist_without_catalog_work(api: Api) -> None:
    await bootstrap(api)
    response = await api.client.post(
        "/api/v1/watchlist", json={"provider": "tmdb", "provider_id": 1, "seen": False}
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"movies": [{**ABOUT_TIME, "seen": False}], "limit": 100}
    assert api.watchlist.commits == 1
    assert (
        not api.catalog.queries
        and not api.movies.queries
        and api.admission.admissions == 0
    )


async def test_seen_returns_seen(api: Api) -> None:
    await bootstrap(api)
    response = await api.client.post(
        "/api/v1/watchlist", json={"provider": "tmdb", "provider_id": 1, "seen": True}
    )
    assert response.status_code == 200
    assert response.json()["movies"] == [{**ABOUT_TIME, "seen": True}]


@pytest.mark.parametrize(
    "body",
    [
        *(
            {"provider": "tmdb", "provider_id": i, "seen": False}
            for i in (True, "1", 1.5, 0, -1, 2**53)
        ),
        {"provider": "other", "provider_id": 1, "seen": False},
        {"provider": "tmdb", "provider_id": 1},
        *(
            {"provider": "tmdb", "provider_id": 1, "seen": value}
            for value in ("true", 1, 0, None)
        ),
        {"provider": "tmdb", "provider_id": 1, "seen": False, "title": "unexpected"},
        {
            "provider": "tmdb",
            "provider_id": 1,
            "seen": False,
            "profile_id": "unexpected",
        },
        {},
    ],
)
async def test_invalid_body_is_empty_500_without_storage(
    api: Api, body: object
) -> None:
    await bootstrap(api)
    assert_failure(await api.client.post("/api/v1/watchlist", json=body))
    assert api.watchlist.operations == []


@pytest.mark.parametrize("content", [b"{", b"\xff \xff"])
async def test_malformed_json_is_silent(api: Api, content: bytes) -> None:
    await bootstrap(api)
    assert_failure(
        await api.client.post(
            "/api/v1/watchlist",
            content=content,
            headers={"content-type": "application/json"},
        )
    )
    assert api.watchlist.operations == []


async def test_missing_movie_cap_and_seen_at_cap(api: Api) -> None:
    await bootstrap(api)
    assert_failure(
        await api.client.post(
            "/api/v1/watchlist",
            json={"provider": "tmdb", "provider_id": 999, "seen": False},
        )
    )
    for i in range(1, GUEST_WATCHLIST_LIMIT + 1):
        assert (
            await api.client.post(
                "/api/v1/watchlist",
                json={"provider": "tmdb", "provider_id": i, "seen": False},
            )
        ).status_code == 200
    before = dict(api.watchlist.memberships)
    assert_failure(
        await api.client.post(
            "/api/v1/watchlist",
            json={
                "provider": "tmdb",
                "provider_id": GUEST_WATCHLIST_LIMIT + 1,
                "seen": False,
            },
        )
    )
    assert api.watchlist.memberships == before
    response = await api.client.post(
        "/api/v1/watchlist", json={"provider": "tmdb", "provider_id": 4, "seen": True}
    )
    assert response.status_code == 200
    assert len(response.json()["movies"]) == GUEST_WATCHLIST_LIMIT


async def test_cookie_ownership_and_origin(api: Api) -> None:
    await bootstrap(api)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(api.services)),
        base_url="https://app.test",
    ) as other:
        assert_failure(
            await other.post(
                "/api/v1/watchlist",
                json={"provider": "tmdb", "provider_id": 1, "seen": False},
            )
        )
    for headers in ({"origin": "https://evil.test"}, {"sec-fetch-site": "cross-site"}):
        assert_failure(
            await api.client.post(
                "/api/v1/watchlist",
                json={"provider": "tmdb", "provider_id": 2, "seen": False},
                headers=headers,
            )
        )
    assert not api.watchlist.memberships


async def test_only_post_delete_and_patch_are_served(api: Api) -> None:
    await bootstrap(api)
    for method in ("GET", "PUT"):
        assert (
            await api.client.request(method, "/api/v1/watchlist")
        ).status_code == 405


def movie_body(provider_id: int = 1, **extra: object) -> dict[str, object]:
    return {"provider": "tmdb", "provider_id": provider_id, **extra}


def assert_empty_204(response: httpx.Response) -> None:
    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"


async def test_remove_returns_empty_204_no_store(api: Api) -> None:
    await bootstrap(api)
    assert (
        await api.client.post("/api/v1/watchlist", json=movie_body(seen=False))
    ).status_code == 200
    assert_empty_204(
        await api.client.request("DELETE", "/api/v1/watchlist", json=movie_body())
    )
    assert not api.watchlist.memberships
    assert_empty_204(
        await api.client.request("DELETE", "/api/v1/watchlist", json=movie_body())
    )
    assert (await api.client.get("/api/v1/profile")).json()["watchlist"]["movies"] == []


async def test_set_seen_returns_empty_204_no_store(api: Api) -> None:
    await bootstrap(api)
    assert (
        await api.client.post("/api/v1/watchlist", json=movie_body(seen=False))
    ).status_code == 200
    assert_empty_204(
        await api.client.patch("/api/v1/watchlist", json=movie_body(seen=True))
    )
    assert (await api.client.get("/api/v1/profile")).json()["watchlist"]["movies"] == [
        {**ABOUT_TIME, "seen": True}
    ]
    assert_empty_204(
        await api.client.patch("/api/v1/watchlist", json=movie_body(seen=False))
    )
    assert (await api.client.get("/api/v1/profile")).json()["watchlist"]["movies"] == [
        {**ABOUT_TIME, "seen": False}
    ]


async def test_remove_and_set_seen_on_absent_movie_succeed(api: Api) -> None:
    await bootstrap(api)
    for provider_id in (2, 999):
        assert_empty_204(
            await api.client.request(
                "DELETE", "/api/v1/watchlist", json=movie_body(provider_id)
            )
        )
        assert_empty_204(
            await api.client.patch(
                "/api/v1/watchlist", json=movie_body(provider_id, seen=True)
            )
        )
    assert not api.watchlist.memberships


MUTATION_FAILURES: list[tuple[str, dict[str, object]]] = [
    ("DELETE", {"provider": "tmdb", "provider_id": 1, "title": "unexpected"}),
    ("DELETE", {"provider": "tmdb", "provider_id": 1, "seen": True}),
    ("DELETE", {"provider": "tmdb", "provider_id": "1"}),
    ("DELETE", {"provider": "other", "provider_id": 1}),
    ("DELETE", {"provider": "tmdb", "provider_id": 2**53}),
    ("DELETE", {}),
    ("PATCH", {"provider": "tmdb", "provider_id": 1}),
    ("PATCH", {"provider": "tmdb", "provider_id": 1, "seen": 1}),
    ("PATCH", {"provider": "tmdb", "provider_id": 1, "seen": "true"}),
    ("PATCH", {"provider": "tmdb", "provider_id": 1, "seen": None}),
    ("PATCH", {"provider": "tmdb", "provider_id": "1", "seen": True}),
    (
        "PATCH",
        {"provider": "tmdb", "provider_id": 1, "seen": True, "title": "unexpected"},
    ),
    ("PATCH", {}),
]


@pytest.mark.parametrize(("method", "body"), MUTATION_FAILURES)
async def test_mutation_failures_are_empty_500(
    api: Api, method: str, body: object
) -> None:
    await bootstrap(api)
    assert (
        await api.client.post("/api/v1/watchlist", json=movie_body(seen=False))
    ).status_code == 200
    before, operations = dict(api.watchlist.memberships), len(api.watchlist.operations)
    assert_failure(await api.client.request(method, "/api/v1/watchlist", json=body))
    assert api.watchlist.memberships == before
    assert len(api.watchlist.operations) == operations


@pytest.mark.parametrize("method", ["DELETE", "PATCH"])
async def test_mutation_malformed_json_origin_and_cookie_fail(
    api: Api, method: str
) -> None:
    await bootstrap(api)
    assert (
        await api.client.post("/api/v1/watchlist", json=movie_body(seen=False))
    ).status_code == 200
    before = dict(api.watchlist.memberships)
    body = movie_body(seen=True) if method == "PATCH" else movie_body()
    for content in (b"{", b"\xff \xff"):
        assert_failure(
            await api.client.request(
                method,
                "/api/v1/watchlist",
                content=content,
                headers={"content-type": "application/json"},
            )
        )
    for headers in ({"origin": "https://evil.test"}, {"sec-fetch-site": "cross-site"}):
        assert_failure(
            await api.client.request(
                method, "/api/v1/watchlist", json=body, headers=headers
            )
        )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(api.services)),
        base_url="https://app.test",
    ) as other:
        assert_failure(await other.request(method, "/api/v1/watchlist", json=body))
    assert api.watchlist.memberships == before


async def test_mutations_do_no_catalog_or_usage_work(api: Api) -> None:
    await bootstrap(api)
    assert (
        await api.client.post("/api/v1/watchlist", json=movie_body(seen=False))
    ).status_code == 200
    assert_empty_204(
        await api.client.patch("/api/v1/watchlist", json=movie_body(seen=True))
    )
    assert_empty_204(
        await api.client.request("DELETE", "/api/v1/watchlist", json=movie_body())
    )
    assert (
        not api.catalog.queries
        and not api.movies.queries
        and api.admission.admissions == 0
    )


async def test_save_by_id(api: Api) -> None:
    await bootstrap(api)
    api.watchlist.eligible.add(1)
    response = await api.client.post("/api/v1/watchlist", json={"id": 1, "seen": False})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"movies": [{**ABOUT_TIME, "seen": False}], "limit": 100}


async def test_save_by_id_off_the_timeline_fails(api: Api) -> None:
    await bootstrap(api)
    assert_failure(
        await api.client.post("/api/v1/watchlist", json={"id": 1, "seen": False})
    )
    assert not api.watchlist.memberships


async def test_patch_by_id_sets_seen(api: Api) -> None:
    await bootstrap(api)
    assert (
        await api.client.post("/api/v1/watchlist", json=movie_body(seen=False))
    ).status_code == 200
    assert_empty_204(
        await api.client.patch("/api/v1/watchlist", json={"id": 1, "seen": True})
    )
    assert (await api.client.get("/api/v1/profile")).json()["watchlist"]["movies"] == [
        {**ABOUT_TIME, "seen": True}
    ]


async def test_delete_by_id(api: Api) -> None:
    await bootstrap(api)
    assert (
        await api.client.post("/api/v1/watchlist", json=movie_body(seen=False))
    ).status_code == 200
    assert_empty_204(
        await api.client.request("DELETE", "/api/v1/watchlist", json={"id": 1})
    )
    assert (await api.client.get("/api/v1/profile")).json()["watchlist"]["movies"] == []


@pytest.mark.parametrize(
    "body",
    [
        {"id": 1},
        {"id": 0, "seen": True},
        {"id": 2**53, "seen": True},
        {"id": True, "seen": True},
        {"id": "1", "seen": True},
        {"id": 1, "seen": "yes"},
        {"id": 1, "provider": "tmdb", "provider_id": 1, "seen": True},
    ],
)
@pytest.mark.parametrize("method", ["POST", "PATCH"])
async def test_invalid_id_bodies_fail(
    api: Api, method: str, body: dict[str, object]
) -> None:
    await bootstrap(api)
    api.watchlist.eligible.add(1)
    assert_failure(await api.client.request(method, "/api/v1/watchlist", json=body))
    assert not api.watchlist.memberships


@pytest.mark.parametrize(
    "body",
    [{"id": 0}, {"id": "1"}, {"id": 1, "seen": True}, {"id": 1, "provider": "tmdb"}],
)
async def test_invalid_id_delete_bodies_fail(api: Api, body: dict[str, object]) -> None:
    await bootstrap(api)
    assert_failure(await api.client.request("DELETE", "/api/v1/watchlist", json=body))
