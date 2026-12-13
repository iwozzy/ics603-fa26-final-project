import json
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest

from lumiere.adapters.outbound.clients.tmdb_movie_credits.client import (
    TMDBMovieCreditsCatalog,
)
from lumiere.domain.errors import HydrationFailed, HydrationThrottled
from lumiere.domain.movie_credits import (
    CreditPerson,
    HydratedCredit,
    HydratedMovie,
    HydratedMovieDetails,
)

SAMPLES = Path(__file__).resolve().parents[4] / "docs/samples/api/tmdb/v3/movies"
FIXTURE = SAMPLES / "details_credits.json"
PROVIDER_ID = 161
OCEANS_OVERVIEW = (
    "Less than 24 hours into his parole, charismatic thief Danny Ocean is already "
    "rolling out his next plan: In one night, Danny's hand-picked crew of "
    "specialists will attempt to steal more than $150 million from three Las Vegas "
    "casinos. But to score the cash, Danny risks his chances of reconciling with "
    "ex-wife, Tess."
)


class FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def unexpected_throttle(error: HydrationThrottled) -> None:
    pytest.fail(f"Unexpected provider throttle: {error}")


def cast_credit(n: int, **overrides: object) -> dict[str, object]:
    return {
        "id": 1000 + n,
        "credit_id": f"cast-{n}",
        "name": f"Actor {n}",
        "profile_path": f"/actor-{n}.jpg",
        "character": f"Role {n}",
        "order": n,
        **overrides,
    }


def crew_credit(n: int, **overrides: object) -> dict[str, object]:
    return {
        "id": 2000 + n,
        "credit_id": f"crew-{n}",
        "name": f"Crew {n}",
        "profile_path": None,
        "department": "Directing",
        "job": "Director",
        **overrides,
    }


def movie_response(
    cast: Iterable[dict[str, object]] = (),
    crew: Iterable[dict[str, object]] = (),
    **overrides: object,
) -> dict[str, object]:
    return {
        "id": PROVIDER_ID,
        "title": "Film",
        "credits": {"cast": list(cast), "crew": list(crew)},
        **overrides,
    }


async def fetch_response(
    response: httpx.Response,
    *,
    max_bytes: int = 10 * 1024 * 1024,
    on_throttle: Callable[[HydrationThrottled], None] = unexpected_throttle,
    provider_id: int = PROVIDER_ID,
) -> HydratedMovie:
    transport = httpx.MockTransport(lambda _: response)
    async with httpx.AsyncClient(
        base_url="https://catalog.test", transport=transport
    ) as client:
        return await TMDBMovieCreditsCatalog(
            client, FixedClock(), on_throttle=on_throttle, max_bytes=max_bytes
        ).fetch(provider_id)


async def fetch_json(payload: object) -> HydratedMovie:
    return await fetch_response(httpx.Response(200, json=payload))


async def fetch_sample(path: Path) -> HydratedMovie:
    payload = json.loads(path.read_text())
    return await fetch_response(
        httpx.Response(200, content=path.read_bytes()), provider_id=payload["id"]
    )


async def test_fetch_requests_movie_details_with_credits() -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=movie_response())

    async with httpx.AsyncClient(
        base_url="https://catalog.test", transport=httpx.MockTransport(respond)
    ) as client:
        await TMDBMovieCreditsCatalog(
            client, FixedClock(), on_throttle=unexpected_throttle
        ).fetch(PROVIDER_ID)
    assert len(requests) == 1
    assert requests[0].url.path == "/3/movie/161"
    assert dict(requests[0].url.params) == {"append_to_response": "credits"}


async def test_maps_ocean_s_eleven_sample() -> None:
    movie = await fetch_sample(FIXTURE)
    assert movie.details == HydratedMovieDetails(
        161,
        "Ocean's Eleven",
        OCEANS_OVERVIEW,
        "/hQQCdZrsHtZyR6NbKH2YyCqd2fR.jpg",
        "/ncoqdHs1poUaBqyKic9YI8ai7MP.jpg",
        date(2001, 12, 7),
        "http://www.warnerbros.co.uk/movies/oceans-eleven",
        "tt0240772",
        116,
        "Are you in or out?",
    )
    cast = [credit for credit in movie.credits if credit.credit_type == "cast"]
    crew = [credit for credit in movie.credits if credit.credit_type == "crew"]
    assert [credit.order for credit in cast] == list(range(14))
    assert len(crew) == 17
    assert len(movie.people) == 30
    assert cast[0] == HydratedCredit(
        "52fe4220c3a36847f8006167", 1461, "cast", "Danny Ocean", None, None, 0
    )
    assert CreditPerson(1461, "George Clooney", "/dt0a7DT0SQeHb7NpURD6ifyEzsN.jpg") in (
        movie.people
    )


@pytest.mark.parametrize(
    ("name", "counts"),
    [
        ("details_credits.json", (14, 17, 30)),
        ("details_credits_2.json", (14, 18, 30)),
        ("details_credits_3.json", (14, 39, 50)),
    ],
)
async def test_keeps_expected_counts_for_samples(
    name: str, counts: tuple[int, int, int]
) -> None:
    movie = await fetch_sample(SAMPLES / name)
    cast = [credit for credit in movie.credits if credit.credit_type == "cast"]
    crew = [credit for credit in movie.credits if credit.credit_type == "crew"]
    assert (len(cast), len(crew), len(movie.people)) == counts


async def test_crew_job_match_ignores_case_and_whitespace() -> None:
    movie = await fetch_json(
        movie_response(
            crew=[
                crew_credit(1, job=" DIRECTOR "),
                crew_credit(2, job="Production Design", department="Art"),
            ]
        )
    )
    assert [credit.provider_credit_id for credit in movie.credits] == ["crew-1"]
    assert movie.credits[0].job == "DIRECTOR"
    assert [person.provider_id for person in movie.people] == [2001]


@pytest.mark.parametrize(
    ("ordered", "kept"),
    [
        # 14 ordered and two unordered: the unordered two are dropped.
        (14, [*range(14)]),
        # 12 ordered: the first two unordered by list position fill the rest.
        (12, [*range(12), None, None]),
    ],
)
async def test_cast_takes_lowest_orders_with_missing_last(
    ordered: int, kept: list[int | None]
) -> None:
    credits = [cast_credit(n) for n in range(ordered)]
    credits += [cast_credit(100 + n, order=None) for n in range(16 - ordered)]
    shuffled = credits[7:] + credits[:7]
    shuffled.reverse()
    movie = await fetch_json(movie_response(cast=shuffled))
    assert [credit.order for credit in movie.credits] == kept
    if ordered == 12:
        # List position breaks the tie: the reversal puts the highest ids first.
        unordered = [c.provider_credit_id for c in movie.credits if c.order is None]
        assert unordered == ["cast-103", "cast-102"]


async def test_blank_named_person_drops_credit() -> None:
    movie = await fetch_json(
        movie_response(cast=[cast_credit(0, name="  "), cast_credit(1)])
    )
    assert [credit.provider_credit_id for credit in movie.credits] == ["cast-1"]
    assert [person.provider_id for person in movie.people] == [1001]


async def test_placeholders_become_null() -> None:
    movie = await fetch_json(
        movie_response(
            homepage="",
            tagline="",
            imdb_id="",
            release_date="",
            runtime=0,
            overview=" ",
            poster_path="",
            backdrop_path=None,
        )
    )
    assert movie.details == HydratedMovieDetails(
        PROVIDER_ID, "Film", None, None, None, None, None, None, None, None
    )


async def test_nul_characters_removed_and_out_of_range_integers_null() -> None:
    movie = await fetch_json(
        movie_response(
            cast=[cast_credit(0, character="x\u0000", order=2**31)],
            title="A\u0000B",
            runtime=2**31,
        )
    )
    assert movie.details.title == "AB"
    assert movie.details.runtime is None
    assert movie.credits[0].character == "x"
    assert movie.credits[0].order is None


async def test_integer_bounds_keep_the_largest_column_value() -> None:
    movie = await fetch_json(
        movie_response(cast=[cast_credit(0, order=2**31 - 1)], runtime=2**31 - 1)
    )
    assert movie.details.runtime == 2**31 - 1
    assert movie.credits[0].order == 2**31 - 1


async def test_same_person_in_cast_and_crew_appears_once_in_people() -> None:
    movie = await fetch_json(
        movie_response(
            cast=[cast_credit(0, id=7, name="Both")],
            crew=[crew_credit(0, id=7, name="Both Later")],
        )
    )
    assert len(movie.credits) == 2
    assert movie.people == (CreditPerson(7, "Both", "/actor-0.jpg"),)


async def test_repeated_identical_credit_collapses() -> None:
    movie = await fetch_json(movie_response(cast=[cast_credit(0), cast_credit(0)]))
    assert [credit.provider_credit_id for credit in movie.credits] == ["cast-0"]


async def test_conflicting_credit_id_is_permanent() -> None:
    with pytest.raises(HydrationFailed) as failure:
        await fetch_json(
            movie_response(cast=[cast_credit(0), cast_credit(0, character="Other")])
        )
    assert failure.value.category == "provider_credit_conflict"
    assert not failure.value.retryable


async def test_404_is_not_found() -> None:
    with pytest.raises(HydrationFailed) as failure:
        await fetch_response(httpx.Response(404, text="missing"))
    assert failure.value.category == "provider_not_found"
    assert not failure.value.retryable


async def test_401_is_provider_status_not_retryable() -> None:
    with pytest.raises(HydrationFailed) as failure:
        await fetch_response(httpx.Response(401, text="synthetic failure"))
    assert failure.value.category == "provider_status"
    assert not failure.value.retryable
    assert "synthetic failure" not in str(failure.value)


async def test_503_is_retryable() -> None:
    with pytest.raises(HydrationFailed) as failure:
        await fetch_response(httpx.Response(503))
    assert failure.value.category == "provider_status"
    assert failure.value.retryable


async def test_429_throttles_with_retry_after() -> None:
    receipts: list[HydrationThrottled] = []
    with pytest.raises(HydrationThrottled) as failure:
        await fetch_response(
            httpx.Response(429, headers={"Retry-After": "120"}),
            on_throttle=receipts.append,
        )
    assert receipts == [failure.value]
    assert failure.value.retry_after_seconds == 120.0


async def test_identity_mismatch() -> None:
    with pytest.raises(HydrationFailed) as failure:
        await fetch_json(movie_response(id=999))
    assert failure.value.category == "provider_identity_mismatch"
    assert not failure.value.retryable


@pytest.mark.parametrize("title", ["  ", "\u0000 ", None])
async def test_blank_title_is_provider_response(title: str | None) -> None:
    with pytest.raises(HydrationFailed) as failure:
        await fetch_json(movie_response(title=title))
    assert failure.value.category == "provider_response"


async def test_out_of_range_person_id_is_provider_response() -> None:
    with pytest.raises(HydrationFailed) as failure:
        await fetch_json(movie_response(cast=[cast_credit(0, id=2**63)]))
    assert failure.value.category == "provider_response"


async def test_oversize_is_provider_oversize() -> None:
    with pytest.raises(HydrationFailed) as failure:
        await fetch_response(
            httpx.Response(200, content=FIXTURE.read_bytes()), max_bytes=1024
        )
    assert failure.value.category == "provider_oversize"


async def test_transport_failure_is_retryable() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("synthetic", request=request)

    async with httpx.AsyncClient(
        base_url="https://catalog.test", transport=httpx.MockTransport(respond)
    ) as client:
        with pytest.raises(HydrationFailed) as failure:
            await TMDBMovieCreditsCatalog(
                client, FixedClock(), on_throttle=unexpected_throttle
            ).fetch(PROVIDER_ID)
    assert failure.value.category == "provider_transport"
    assert failure.value.retryable


async def test_nul_in_credit_id_is_provider_response() -> None:
    with pytest.raises(HydrationFailed) as failure:
        await fetch_json(movie_response(cast=[cast_credit(0, credit_id="ab\u0000c")]))
    assert failure.value.category == "provider_response"
