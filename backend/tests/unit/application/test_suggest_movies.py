from datetime import UTC, date, datetime
from typing import override
from uuid import uuid4

import pytest

from lumiere.application.ports.suggestion import SuggestMoviesPort
from lumiere.application.title_validation import TitleValidator
from lumiere.application.use_cases.suggest_movies import SuggestMovies
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_suggestions import SuggestMoviesResult
from lumiere.domain.people import CatalogProvider
from lumiere.domain.watchlist import WatchlistMovie
from tests.fakes.following import MemoryFollowing
from tests.fakes.gate import AdmittingGate
from tests.fakes.movie_search import FakeMovieCatalog, FakeMoviesQueue, sample_movie
from tests.fakes.movie_suggestions import FakeMovieSuggester
from tests.fakes.profile import MemoryProfile
from tests.fakes.search import FakeAdmission, FakeClock, sample_person
from tests.fakes.watchlist import MemoryWatchlist

CONTEXT = GuestContext(uuid4(), "synthetic-ip")


def seeded_profile() -> MemoryProfile:
    following, watchlist = MemoryFollowing(), MemoryWatchlist()
    following.people[7] = sample_person(70, name="Greta Gerwig")
    following.memberships[CONTEXT.profile_id, 7] = datetime(2026, 1, 1, tzinfo=UTC)
    for movie_id, title, seen, year in (
        (1, "Lady Bird", True, 2017),
        (2, "Little Women", False, 2019),
    ):
        watchlist.movies[movie_id] = WatchlistMovie(
            CatalogProvider.TMDB,
            movie_id,
            title,
            date(year, 1, 1),
            None,
            None,
            False,
            movie_id,
        )
        watchlist.memberships[CONTEXT.profile_id, movie_id] = (movie_id, seen)
    return MemoryProfile(following, watchlist)


def suggest(
    suggester: FakeMovieSuggester,
    *,
    profile: MemoryProfile | None = None,
    catalog: FakeMovieCatalog | None = None,
    admission: FakeAdmission | None = None,
    queue: FakeMoviesQueue | None = None,
) -> SuggestMovies:
    admission = admission or FakeAdmission()
    return SuggestMovies(
        profile or MemoryProfile(MemoryFollowing(), MemoryWatchlist()),
        suggester,
        admission,
        FakeClock(),
        TitleValidator(catalog or FakeMovieCatalog(), AdmittingGate(admission)),
        queue or FakeMoviesQueue(),
    )


async def test_prompt_built_from_stored_profile() -> None:
    suggester = FakeMovieSuggester()
    use_case: SuggestMoviesPort = suggest(suggester, profile=seeded_profile())
    await use_case.execute(CONTEXT)
    assert suggester.prompts == [
        '{"following":["Greta Gerwig"],"watchlist":["Little Women"],"seen":["Lady Bird"]}'
    ]


async def test_read_failure_charges_nothing() -> None:
    profile, admission, suggester = (
        seeded_profile(),
        FakeAdmission(),
        FakeMovieSuggester(),
    )
    profile.error = RuntimeError("database down")
    with pytest.raises(RuntimeError):
        await suggest(suggester, profile=profile, admission=admission).execute(CONTEXT)
    assert admission.budgets == []
    assert suggester.prompts == []


async def test_charges_llm_budget_before_model() -> None:
    admission = FakeAdmission()
    charged_before_model: list[list[str]] = []

    class CheckingSuggester(FakeMovieSuggester):
        @override
        async def suggest_titles(self, prompt: str) -> tuple[str, ...]:
            charged_before_model.append(list(admission.budgets))
            return await super().suggest_titles(prompt)

    await suggest(CheckingSuggester(), admission=admission).execute(CONTEXT)
    assert charged_before_model == [["llm_provider"]]


async def test_quota_rejection_skips_model() -> None:
    suggester = FakeMovieSuggester(("A",))
    with pytest.raises(SearchFailed) as raised:
        await suggest(
            suggester, admission=FakeAdmission(SearchFailed("quota"))
        ).execute(CONTEXT)
    assert raised.value.category == "quota"
    assert suggester.prompts == []


async def test_model_failure_is_provider_failure() -> None:
    with pytest.raises(SearchFailed) as raised:
        await suggest(FakeMovieSuggester(error=RuntimeError("secret detail"))).execute(
            CONTEXT
        )
    assert raised.value.category == "provider"
    assert raised.value.__cause__ is None


async def test_only_first_three_titles_searched() -> None:
    catalog = FakeMovieCatalog(
        pages={f"T{i}": (sample_movie(i + 1, title=f"T{i}"),) for i in range(5)}
    )
    titles = tuple(f"T{i}" for i in range(5))
    result = await suggest(FakeMovieSuggester(titles), catalog=catalog).execute(CONTEXT)
    assert sorted(catalog.queries) == ["T0", "T1", "T2"]
    assert [m.provider_id for m in result.movies] == [1, 2, 3]


async def test_duplicates_collapse() -> None:
    a = sample_movie(1, title="A")
    catalog = FakeMovieCatalog(pages={"A": (a,), "B": (sample_movie(1, title="B"),)})
    queue = FakeMoviesQueue()
    result = await suggest(
        FakeMovieSuggester(("A", "A", "B")), catalog=catalog, queue=queue
    ).execute(CONTEXT)
    assert result == SuggestMoviesResult((a,), suggested_count=3)
    assert queue.batches == [(a,)]


async def test_zero_movies_is_success() -> None:
    queue = FakeMoviesQueue()
    result = await suggest(
        FakeMovieSuggester(("A", "B", "C")), catalog=FakeMovieCatalog(), queue=queue
    ).execute(CONTEXT)
    assert result == SuggestMoviesResult((), suggested_count=3, missed_count=3)
    assert queue.batches == []


async def test_empty_model_reply_searches_nothing() -> None:
    catalog = FakeMovieCatalog()
    result = await suggest(FakeMovieSuggester(("", "  ")), catalog=catalog).execute(
        CONTEXT
    )
    assert result == SuggestMoviesResult(())
    assert catalog.queries == []


async def test_refused_searches_count_as_dropped() -> None:
    # The model call is admitted, but the provider gate refuses every search
    # (e.g. the guest's TMDB budget is spent): no catalog request is made.
    admission = FakeAdmission()
    gate = AdmittingGate(admission)
    gate.error = SearchFailed("quota")
    catalog = FakeMovieCatalog((sample_movie(1, title="A"),))
    use_case = SuggestMovies(
        MemoryProfile(MemoryFollowing(), MemoryWatchlist()),
        FakeMovieSuggester(("A", "B", "C")),
        admission,
        FakeClock(),
        TitleValidator(catalog, gate),
        FakeMoviesQueue(),
    )
    result = await use_case.execute(CONTEXT)
    assert result == SuggestMoviesResult((), suggested_count=3, dropped_count=3)
    assert catalog.queries == []


async def test_queue_error_ignored() -> None:
    a = sample_movie(1, title="A")
    result = await suggest(
        FakeMovieSuggester(("A",)),
        catalog=FakeMovieCatalog((a,)),
        queue=FakeMoviesQueue(error=RuntimeError("queue full")),
    ).execute(CONTEXT)
    assert result.movies == (a,)
