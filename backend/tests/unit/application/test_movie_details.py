from datetime import date
from uuid import UUID

import pytest

from lumiere.application.use_cases.movie_details import GetMovieDetails
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import MovieDetailsFailed
from lumiere.domain.movie_details import MovieCredit, MovieDetails
from lumiere.domain.timeline import MAX_MOVIE_ID
from tests.fakes.movie_details import StubMovieDetails

CONTEXT = GuestContext(UUID(int=1), "synthetic-ip")
CREDIT = MovieCredit(
    17, "tmdb", 287, "Brad Pitt", None, "cast", "Ladybug", 0, "Acting", None
)
DETAILS = MovieDetails(
    5, "Bullet Train", "Assassins.", None, date(2022, 8, 3), (CREDIT,)
)


@pytest.mark.parametrize("movie_id", [0, -1, MAX_MOVIE_ID + 1, True])
async def test_invalid_movie_id_fails_without_storage(movie_id: int) -> None:
    stub = StubMovieDetails({5: DETAILS})
    with pytest.raises(MovieDetailsFailed) as error:
        await GetMovieDetails(stub).execute(movie_id, True, CONTEXT)
    assert error.value.category == "invalid_request"
    assert stub.opened == 0 and stub.calls == []


async def test_missing_movie_is_not_found() -> None:
    stub = StubMovieDetails({5: DETAILS})
    with pytest.raises(MovieDetailsFailed) as error:
        await GetMovieDetails(stub).execute(6, True, CONTEXT)
    assert error.value.category == "not_found"


async def test_returns_details_and_passes_include_flag() -> None:
    stub = StubMovieDetails({5: DETAILS})
    assert await GetMovieDetails(stub).execute(5, True, CONTEXT) == DETAILS
    assert stub.calls == [(5, True)]
    assert stub.profiles == [CONTEXT.profile_id]


async def test_without_credits_the_stub_omits_them() -> None:
    stub = StubMovieDetails({5: DETAILS})
    result = await GetMovieDetails(stub).execute(5, False, CONTEXT)
    assert result.credits is None
    assert stub.calls == [(5, False)]
