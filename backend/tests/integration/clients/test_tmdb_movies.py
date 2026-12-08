import asyncio
import gzip
import json
from collections.abc import AsyncIterator
from datetime import date as calendar_date
from pathlib import Path
from typing import override
from uuid import uuid4

import httpx
import pytest

from lumiere.adapters.outbound.clients.tmdb_movies.client import TMDBMovieCatalog
from lumiere.application.use_cases.search_movies import SearchMovies
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import ProviderThrottled, SearchFailed, SearchThrottled
from tests.fakes.gate import AdmittingGate
from tests.fakes.movie_search import FakeMoviesQueue
from tests.fakes.search import FakeAdmission, FakeClock

FIXTURE = (
    Path(__file__).resolve().parents[4] / "docs/samples/api/tmdb/v3/search/movie.json"
)


async def test_movie_fixture_order_metadata_and_request() -> None:
    requests: list[httpx.Request] = []
    payload = json.loads(FIXTURE.read_text())

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=payload)

    async with httpx.AsyncClient(
        base_url="https://catalog.test", transport=httpx.MockTransport(respond)
    ) as client:
        movies = await TMDBMovieCatalog(client).search_first_page("About Time")
    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert requests[0].url.path == "/3/search/movie"
    assert dict(requests[0].url.params) == {"query": "About Time"}
    assert [m.provider_id for m in movies[:7]] == [
        122906,
        593954,
        22494,
        1839678,
        763957,
        1360882,
        1624269,
    ]
    assert [m.release_year for m in movies[:2]] == [2013, 1962]
    assert (
        movies[0].poster_image_url
        == "https://image.tmdb.org/t/p/w92/ls6zswrOZVhCXQBh96DlbnLBajM.jpg"
    )
    assert movies[0].overview == payload["results"][0]["overview"].strip()
    assert movies[5].poster_image_url is None
    assert movies[0].release_date == calendar_date(2013, 6, 27)
    assert movies[0].provider_poster_path == "/ls6zswrOZVhCXQBh96DlbnLBajM.jpg"
    assert movies[5].provider_poster_path is None


@pytest.mark.parametrize(
    "date,year,want_date",
    [
        (None, None, None),
        (3, None, None),
        ("", None, None),
        ("2023-02-29", None, None),
        ("20240229", None, None),
        ("2024-02-29", 2024, calendar_date(2024, 2, 29)),
        ("9999-12-31", 9999, calendar_date(9999, 12, 31)),
        ("2023-13-01", None, None),
    ],
)
async def test_movie_required_strict_optional_tolerant(
    date: object, year: int | None, want_date: calendar_date | None
) -> None:
    invalid = [None, {}, {"id": 1}, {"id": 1, "title": 4}, {"id": 1, "title": " "}]
    invalid += [{"id": v, "title": "Skip"} for v in (True, "42", 0, -1, 1.5, 2**53)]
    valid: list[dict[str, object]] = [
        {
            "id": i,
            "title": " 李😀 ",
            "release_date": date,
            "poster_path": [],
            "overview": {},
            "adult": True,
            "extra": "ignored",
        }
        for i in range(1, 9)
    ]
    async with httpx.AsyncClient(
        base_url="https://catalog.test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"results": invalid + valid})
        ),
    ) as client:
        result = await SearchMovies(
            TMDBMovieCatalog(client),
            AdmittingGate(FakeAdmission(), FakeClock()),
            FakeMoviesQueue(),
        ).execute("Title", GuestContext(uuid4(), "synthetic"))
    assert [m.provider_id for m in result.movies] == [1, 2, 3, 4, 5, 6, 7]
    assert all(
        m.title == "李😀"
        and m.release_year == year
        and m.poster_image_url is None
        and m.overview is None
        for m in result.movies
    )
    assert all(
        m.release_date == want_date and m.provider_poster_path is None
        for m in result.movies
    )


@pytest.mark.parametrize(
    "path,want,stored",
    [
        ("/a.jpg", "https://image.tmdb.org/t/p/w92/a.jpg", "/a.jpg"),
        ("a.jpg", "https://image.tmdb.org/t/p/w92/a.jpg", "/a.jpg"),
        ("//a.jpg", "https://image.tmdb.org/t/p/w92/a.jpg", "/a.jpg"),
        (None, None, None),
        ("", None, None),
        ("/", None, None),
        ("/../a.jpg", None, None),
        ("https://evil.test/a.jpg", None, None),
        ("/a?b", None, None),
        ("/a#b", None, None),
        ("/a b.jpg", None, None),
    ],
)
async def test_movie_optional_poster_and_overview(
    path: object, want: str | None, stored: str | None
) -> None:
    async with httpx.AsyncClient(
        base_url="https://catalog.test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 2**53 - 1,
                            "title": " Title ",
                            "poster_path": path,
                            "overview": "  Full\noverview  ",
                        },
                        {"id": 2, "title": "Minimal", "overview": " "},
                    ]
                },
            )
        ),
    ) as client:
        movies = await TMDBMovieCatalog(client).search_first_page("Title")
    assert movies[0].poster_image_url == want
    assert movies[0].provider_poster_path == stored
    assert movies[0].overview == "Full\noverview"
    assert movies[0].provider_id == 9007199254740991
    assert (
        movies[1].release_year
        is movies[1].overview
        is movies[1].poster_image_url
        is None
    )


async def test_movie_duplicates_preserve_sequence() -> None:
    async with httpx.AsyncClient(
        base_url="https://catalog.test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "results": [
                        {"id": 1, "title": "First"},
                        {"id": 1, "title": "Second"},
                    ]
                },
            )
        ),
    ) as client:
        movies = await TMDBMovieCatalog(client).search_first_page("Title")
    assert [(m.provider_id, m.title) for m in movies] == [(1, "First"), (1, "Second")]


@pytest.mark.parametrize(
    "payload",
    [None, [], {}, {"results": None}, {"results": {}}, {"results": "invalid"}],
)
async def test_movie_invalid_envelope_is_failure(payload: object) -> None:
    async with httpx.AsyncClient(
        base_url="https://catalog.test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=json.dumps(payload))
        ),
    ) as client:
        with pytest.raises(SearchFailed):
            await TMDBMovieCatalog(client).search_first_page("Title")


@pytest.mark.parametrize("records", [[], [None, {}, {"id": True, "title": "No"}]])
async def test_movie_empty_or_all_invalid_is_success(records: list[object]) -> None:
    async with httpx.AsyncClient(
        base_url="https://catalog.test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"results": records})
        ),
    ) as client:
        assert await TMDBMovieCatalog(client).search_first_page("Title") == ()


@pytest.mark.parametrize(
    "kind", ["429", "503", "transport", "json", "oversize", "late"]
)
async def test_movie_failures_are_single_attempt(kind: str) -> None:
    requests: list[httpx.Request] = []

    class LateStream(httpx.AsyncByteStream):
        @override
        async def __aiter__(self) -> AsyncIterator[bytes]:
            await asyncio.sleep(5.1)
            yield b'{"results": []}'

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if kind == "transport":
            raise httpx.ReadTimeout("private detail")
        if kind in ("429", "503"):
            return httpx.Response(int(kind))
        if kind == "late":
            return httpx.Response(200, stream=LateStream())
        if kind == "oversize":
            return httpx.Response(
                200,
                content=gzip.compress(b"x" * 1025),
                headers={"content-encoding": "gzip"},
            )
        return httpx.Response(200, content=b"{")

    async with httpx.AsyncClient(
        base_url="https://catalog.test", transport=httpx.MockTransport(respond)
    ) as client:
        with pytest.raises(SearchFailed):
            await TMDBMovieCatalog(client, max_bytes=1024).search_first_page("Title")
    assert len(requests) == 1


async def test_movie_reporter_failure_is_nonfatal() -> None:
    counts: list[tuple[int, int]] = []

    def broken(selected: int, invalid: int) -> None:
        counts.append((selected, invalid))
        raise RuntimeError("private detail")

    async with httpx.AsyncClient(
        base_url="https://catalog.test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "results": [None]
                    + [{"id": i, "title": "Title"} for i in range(1, 10)]
                },
            )
        ),
    ) as client:
        assert (
            len(
                await TMDBMovieCatalog(client, report=broken).search_first_page("Title")
            )
            == 9
        )
    assert counts == [(7, 1)]


async def test_unusable_unicode_title_does_not_displace_valid_movies() -> None:
    records = [{"id": 99, "title": "\ufeff"}, {"id": 98, "title": " \ufeff \ufeff "}]
    records += [
        {"id": i, "title": "\ufeff Title \ufeff" if i == 1 else "Title"}
        for i in range(1, 9)
    ]
    async with httpx.AsyncClient(
        base_url="https://catalog.test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"results": records})
        ),
    ) as client:
        result = await SearchMovies(
            TMDBMovieCatalog(client),
            AdmittingGate(FakeAdmission(), FakeClock()),
            FakeMoviesQueue(),
        ).execute("Title", GuestContext(uuid4(), "synthetic"))
    assert [movie.provider_id for movie in result.movies] == [1, 2, 3, 4, 5, 6, 7]
    assert all(movie.title == "Title" for movie in result.movies)


async def test_movie_search_429_reports_throttle_and_fails() -> None:
    seen: list[ProviderThrottled] = []
    transport = httpx.MockTransport(
        lambda _: httpx.Response(429, headers={"Retry-After": "120"})
    )
    async with httpx.AsyncClient(
        base_url="https://catalog.test", transport=transport
    ) as client:
        with pytest.raises(SearchThrottled) as raised:
            await TMDBMovieCatalog(client, on_throttle=seen.append).search_first_page(
                "Whiplash"
            )
    assert seen == [raised.value]
    assert raised.value.retry_after_seconds == 120


async def test_movie_search_500_still_provider_response() -> None:
    seen: list[ProviderThrottled] = []
    transport = httpx.MockTransport(lambda _: httpx.Response(500))
    async with httpx.AsyncClient(
        base_url="https://catalog.test", transport=transport
    ) as client:
        with pytest.raises(SearchFailed) as raised:
            await TMDBMovieCatalog(client, on_throttle=seen.append).search_first_page(
                "Whiplash"
            )
    assert raised.value.category == "provider_response"
    assert seen == []
