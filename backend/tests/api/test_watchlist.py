import httpx
import pytest

from lumiere.main import create_app
from tests.api.conftest import Api
from tests.fakes.watchlist import sample_movie

ABOUT_TIME = {'provider': 'tmdb', 'provider_id': 1, 'title': 'Movie 1', 'release_date': '2013-01-01',
              'poster_image_url': None, 'overview': None}


async def bootstrap(api: Api) -> None:
    assert (await api.client.post('/api/v1/guest-session')).status_code == 200
    api.watchlist.profiles.update(identity.profile_id for identity in api.access.tokens.values())
    for i in range(1, 12):
        api.watchlist.movies[i] = sample_movie(i)


def assert_failure(response: httpx.Response) -> None:
    assert response.status_code == 500
    assert response.content == b''
    assert response.headers['cache-control'] == 'no-store'


async def test_add_returns_only_watchlist_without_catalog_work(api: Api) -> None:
    await bootstrap(api)
    response = await api.client.post('/api/v1/watchlist', json={'provider': 'tmdb', 'provider_id': 1, 'seen': False})
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert response.json() == {'movies': [{**ABOUT_TIME, 'seen': False}], 'limit': 10}
    assert api.watchlist.commits == 1
    assert not api.catalog.queries and not api.movies.queries and api.admission.admissions == 0


async def test_seen_returns_seen(api: Api) -> None:
    await bootstrap(api)
    response = await api.client.post('/api/v1/watchlist', json={'provider': 'tmdb', 'provider_id': 1, 'seen': True})
    assert response.status_code == 200
    assert response.json()['movies'] == [{**ABOUT_TIME, 'seen': True}]


@pytest.mark.parametrize('body', [
    *({'provider': 'tmdb', 'provider_id': i, 'seen': False} for i in (True, '1', 1.5, 0, -1, 2**53)),
    {'provider': 'other', 'provider_id': 1, 'seen': False},
    {'provider': 'tmdb', 'provider_id': 1},
    *({'provider': 'tmdb', 'provider_id': 1, 'seen': value} for value in ('true', 1, 0, None)),
    {'provider': 'tmdb', 'provider_id': 1, 'seen': False, 'title': 'unexpected'},
    {'provider': 'tmdb', 'provider_id': 1, 'seen': False, 'profile_id': 'unexpected'},
    {},
])
async def test_invalid_body_is_empty_500_without_storage(api: Api, body: object) -> None:
    await bootstrap(api)
    assert_failure(await api.client.post('/api/v1/watchlist', json=body))
    assert api.watchlist.operations == []


@pytest.mark.parametrize('content', [b'{', b'\xff \xff'])
async def test_malformed_json_is_silent(api: Api, content: bytes) -> None:
    await bootstrap(api)
    assert_failure(await api.client.post('/api/v1/watchlist', content=content, headers={'content-type': 'application/json'}))
    assert api.watchlist.operations == []


async def test_missing_movie_cap_and_seen_at_cap(api: Api) -> None:
    await bootstrap(api)
    assert_failure(await api.client.post('/api/v1/watchlist', json={'provider': 'tmdb', 'provider_id': 999, 'seen': False}))
    for i in range(1, 11):
        assert (await api.client.post('/api/v1/watchlist', json={'provider': 'tmdb', 'provider_id': i, 'seen': False})).status_code == 200
    before = dict(api.watchlist.memberships)
    assert_failure(await api.client.post('/api/v1/watchlist', json={'provider': 'tmdb', 'provider_id': 11, 'seen': False}))
    assert api.watchlist.memberships == before
    response = await api.client.post('/api/v1/watchlist', json={'provider': 'tmdb', 'provider_id': 4, 'seen': True})
    assert response.status_code == 200
    assert len(response.json()['movies']) == 10


async def test_cookie_ownership_and_origin(api: Api) -> None:
    await bootstrap(api)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(api.services)), base_url='https://app.test') as other:
        assert_failure(await other.post('/api/v1/watchlist', json={'provider': 'tmdb', 'provider_id': 1, 'seen': False}))
    for headers in ({'origin': 'https://evil.test'}, {'sec-fetch-site': 'cross-site'}):
        assert_failure(await api.client.post('/api/v1/watchlist', json={'provider': 'tmdb', 'provider_id': 2, 'seen': False}, headers=headers))
    assert not api.watchlist.memberships


async def test_only_post_is_served(api: Api) -> None:
    await bootstrap(api)
    for method in ('GET', 'DELETE'):
        assert (await api.client.request(method, '/api/v1/watchlist')).status_code == 405
