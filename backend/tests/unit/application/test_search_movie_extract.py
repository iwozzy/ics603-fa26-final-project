import asyncio
from datetime import datetime
from typing import override
from uuid import uuid4

import pytest

from lumiere.application.ports.search import MovieExtractSearch
from lumiere.application.provider_dispatch import ProviderGateClosed
from lumiere.application.use_cases.search_movie_extract import SearchMovieExtract
from lumiere.domain.access import GuestContext, ProviderBudget
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_note import SearchMovieExtractResult
from lumiere.domain.movie_photo import MoviePhoto
from lumiere.domain.movie_search import MovieSearchCandidate
from tests.fakes.gate import AdmittingGate, RecordingGate
from tests.fakes.movie_note import FakeTitleExtractor
from tests.fakes.movie_search import FakeMovieCatalog, FakeMoviesQueue, sample_movie
from tests.fakes.search import FakeAdmission, FakeClock

CONTEXT = GuestContext(uuid4(), "synthetic-ip")
NOTE = "> movies ive seen - the truman show - whiplash — sooo stressful - parasite"


def note_search(
    extractor: FakeTitleExtractor,
    catalog: FakeMovieCatalog | None = None,
    *,
    gate: AdmittingGate | None = None,
    queue: FakeMoviesQueue | None = None,
    admission: FakeAdmission | None = None,
    timeout: float = 10,
) -> SearchMovieExtract:
    admission = admission or FakeAdmission()
    return SearchMovieExtract(
        extractor,
        admission,
        FakeClock(),
        catalog or FakeMovieCatalog(),
        gate or AdmittingGate(admission),
        queue or FakeMoviesQueue(),
        title_phase_timeout=timeout,
    )


class BlockingCatalog(FakeMovieCatalog):
    """Every search waits on ``release``; records how each call ended."""

    def __init__(self) -> None:
        super().__init__((sample_movie(),))
        self.release = asyncio.Event()
        self.entered = 0
        self.outcomes: list[str] = []

    @override
    async def search_first_page(self, query: str) -> tuple[MovieSearchCandidate, ...]:
        self.queries.append(query)
        self.entered += 1
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.outcomes.append("cancelled")
            raise
        self.outcomes.append("finished")
        return self.movies


async def test_first_seven_titles_searched_rows_in_title_order() -> None:
    titles = tuple(f"T{i}" for i in range(25))
    catalog = FakeMovieCatalog(
        pages={
            f"T{i}": (sample_movie(i + 1, title=f"T{i}"), sample_movie(100 + i))
            for i in range(25)
        }
    )
    queue, admission = FakeMoviesQueue(), FakeAdmission()
    use_case: MovieExtractSearch = note_search(
        FakeTitleExtractor(titles), catalog, queue=queue, admission=admission
    )
    result = await use_case.execute("  " + NOTE + " ", CONTEXT)
    assert isinstance(result, SearchMovieExtractResult)
    assert result.query == NOTE
    assert sorted(catalog.queries) == sorted(titles[:7])
    assert [m.provider_id for m in result.movies] == [1, 2, 3, 4, 5, 6, 7]
    assert result.extracted_titles == titles[:20]
    assert queue.batches == [result.movies]  # only the displayed rows are saved
    assert admission.budgets == ["llm_provider"] + ["people_provider"] * 7


async def test_failures_empties_and_duplicates_drop_out() -> None:
    m1, m2 = sample_movie(1, title="One"), sample_movie(2, title="Two")
    catalog = FakeMovieCatalog(
        pages={"A": (m1,), "B": (), "D": (sample_movie(1, title="Again"),), "E": (m2,)},
        errors={"C": RuntimeError("private provider detail")},
    )
    result = await note_search(
        FakeTitleExtractor(("A", "B", "C", "D", "E")), catalog
    ).execute(NOTE, CONTEXT)
    assert result.movies == (m1, m2)
    assert result.extracted_titles == ("A", "B", "C", "D", "E")


async def test_out_of_order_completion_keeps_title_order() -> None:
    first, second, third = (sample_movie(i, title=str(i)) for i in (1, 2, 3))
    others_done = asyncio.Event()
    finished: list[str] = []

    class SlowFirst(FakeMovieCatalog):
        @override
        async def search_first_page(
            self, query: str
        ) -> tuple[MovieSearchCandidate, ...]:
            if query == "First":
                await others_done.wait()
            page = await super().search_first_page(query)
            finished.append(query)
            if len(finished) == 2:
                others_done.set()
            return page

    catalog = SlowFirst(
        pages={"First": (first,), "Second": (second,), "Third": (third,)}
    )
    result = await note_search(
        FakeTitleExtractor(("First", "Second", "Third")), catalog
    ).execute(NOTE, CONTEXT)
    assert finished[-1] == "First"
    assert result.movies == (first, second, third)


async def test_all_titles_drop_out_is_empty_result_with_titles() -> None:
    queue = FakeMoviesQueue()
    result = await note_search(
        FakeTitleExtractor(("Whiplash", "Parasite")), FakeMovieCatalog(), queue=queue
    ).execute(NOTE, CONTEXT)
    assert result == SearchMovieExtractResult(NOTE, (), ("Whiplash", "Parasite"))
    assert queue.batches == []


async def test_partial_quota_keeps_admitted_rows() -> None:
    class ThreeTitleAllowance(FakeAdmission):
        def __init__(self) -> None:
            super().__init__()
            self.title_admissions = 0

        @override
        async def admit_and_charge(
            self,
            context: GuestContext,
            now: datetime,
            *,
            budget: ProviderBudget = "people_provider",
        ) -> None:
            if budget == "people_provider":
                self.title_admissions += 1
                if self.title_admissions > 3:
                    raise SearchFailed("quota")
            await super().admit_and_charge(context, now, budget=budget)

    titles = tuple(f"T{i}" for i in range(7))
    catalog = FakeMovieCatalog(
        pages={t: (sample_movie(i + 1, title=t),) for i, t in enumerate(titles)}
    )
    result = await note_search(
        FakeTitleExtractor(titles), catalog, admission=ThreeTitleAllowance()
    ).execute(NOTE, CONTEXT)
    assert [m.provider_id for m in result.movies] == [1, 2, 3]
    assert sorted(catalog.queries) == ["T0", "T1", "T2"]


async def test_phase_timeout_drops_stragglers() -> None:
    never = asyncio.Event()
    fast = sample_movie(2, title="Fast")

    class Straggler(FakeMovieCatalog):
        @override
        async def search_first_page(
            self, query: str
        ) -> tuple[MovieSearchCandidate, ...]:
            if query == "Slow":
                await never.wait()
            return await super().search_first_page(query)

    queue = FakeMoviesQueue()
    result = await note_search(
        FakeTitleExtractor(("Slow", "Fast")),
        Straggler(pages={"Slow": (sample_movie(1),), "Fast": (fast,)}),
        queue=queue,
        timeout=0.05,
    ).execute(NOTE, CONTEXT)
    assert result.movies == (fast,)
    assert queue.batches == [(fast,)]


async def test_cancellation_cancels_all_title_searches_and_enqueues_nothing() -> None:
    catalog, queue = BlockingCatalog(), FakeMoviesQueue()
    titles = tuple(f"T{i}" for i in range(9))
    before = asyncio.all_tasks()
    request = asyncio.create_task(
        note_search(FakeTitleExtractor(titles), catalog, queue=queue).execute(
            NOTE, CONTEXT
        )
    )
    for _ in range(20):
        await asyncio.sleep(0)
    assert catalog.entered == 7
    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request
    assert catalog.outcomes == ["cancelled"] * 7
    assert queue.batches == []
    leftover = asyncio.all_tasks() - before - {request}
    assert not [task for task in leftover if not task.done()]


async def test_invalid_title_is_skipped_without_search() -> None:
    admission = FakeAdmission()
    catalog = FakeMovieCatalog(pages={"Whiplash": (sample_movie(),)})
    result = await note_search(
        FakeTitleExtractor(("é" * 2001, "Whiplash")), catalog, admission=admission
    ).execute(NOTE, CONTEXT)
    assert catalog.queries == ["Whiplash"]
    assert admission.budgets == ["llm_provider", "people_provider"]
    assert result.movies == (sample_movie(),)
    assert result.extracted_titles == ("é" * 2001, "Whiplash")


async def test_gate_closed_drops_title_not_request() -> None:
    admission = FakeAdmission()
    gate = AdmittingGate(admission)
    gate.error = ProviderGateClosed()
    catalog = FakeMovieCatalog((sample_movie(),))
    result = await note_search(
        FakeTitleExtractor(("Whiplash", "Parasite")),
        catalog,
        gate=gate,
        admission=admission,
    ).execute(NOTE, CONTEXT)
    assert result == SearchMovieExtractResult(
        NOTE, (), ("Whiplash", "Parasite"), complete=False
    )
    assert catalog.queries == []


async def test_blank_titles_are_dropped_and_duplicates_kept() -> None:
    extractor = FakeTitleExtractor((" Whiplash ", "", "﻿", "Whiplash"))
    catalog = FakeMovieCatalog((sample_movie(),))
    result = await note_search(extractor, catalog).execute(NOTE, CONTEXT)
    assert result.extracted_titles == ("Whiplash", "Whiplash")
    assert catalog.queries == ["Whiplash", "Whiplash"]
    assert result.movies == (sample_movie(),)


async def test_empty_extraction_is_an_empty_result() -> None:
    catalog, queue = FakeMovieCatalog(), FakeMoviesQueue()
    result = await note_search(FakeTitleExtractor(), catalog, queue=queue).execute(
        NOTE, CONTEXT
    )
    assert result == SearchMovieExtractResult(NOTE, (), ())
    assert catalog.queries == [] and queue.batches == []


@pytest.mark.parametrize(
    "error", [RuntimeError("synthetic note text"), TimeoutError(), ValueError()]
)
async def test_extractor_failure_is_sanitized_and_charge_kept(
    error: Exception,
) -> None:
    admission, catalog = FakeAdmission(), FakeMovieCatalog()
    with pytest.raises(SearchFailed) as raised:
        await note_search(
            FakeTitleExtractor(error=error), catalog, admission=admission
        ).execute(NOTE, CONTEXT)
    assert raised.value.category == "provider"
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__ is True
    assert admission.admissions == 1
    assert catalog.queries == []


async def test_cancellation_propagates() -> None:
    admission = FakeAdmission()
    with pytest.raises(asyncio.CancelledError):
        await note_search(
            FakeTitleExtractor(error=asyncio.CancelledError()), admission=admission
        ).execute(NOTE, CONTEXT)
    assert admission.admissions == 1


async def test_quota_rejection_skips_extraction() -> None:
    extractor = FakeTitleExtractor(("Whiplash",))
    with pytest.raises(SearchFailed) as raised:
        await note_search(
            extractor, admission=FakeAdmission(error=SearchFailed("quota"))
        ).execute(NOTE, CONTEXT)
    assert raised.value.category == "quota"
    assert extractor.notes == []


@pytest.mark.parametrize("query", ["   ", "é" * 2001])
async def test_invalid_query_skips_admission_and_extraction(query: str) -> None:
    admission, extractor = FakeAdmission(), FakeTitleExtractor()
    with pytest.raises(SearchFailed, match="invalid_query"):
        await note_search(extractor, admission=admission).execute(query, CONTEXT)
    assert admission.admissions == 0
    assert extractor.notes == []


async def test_deterministic_misses_keep_the_result_complete() -> None:
    # Empty pages and titles that fail validation answer the same way on a retry.
    catalog = FakeMovieCatalog(pages={"Whiplash": (sample_movie(),)})
    result = await note_search(
        FakeTitleExtractor(("Whiplash", "Unknown", "é" * 2001)), catalog
    ).execute(NOTE, CONTEXT)
    assert result.movies == (sample_movie(),)
    assert result.complete is True


async def test_failed_title_search_marks_the_result_incomplete() -> None:
    catalog = FakeMovieCatalog(
        pages={"Whiplash": (sample_movie(),)},
        errors={"Parasite": RuntimeError("synthetic")},
    )
    result = await note_search(
        FakeTitleExtractor(("Whiplash", "Parasite")), catalog
    ).execute(NOTE, CONTEXT)
    assert result.movies == (sample_movie(),)
    assert result.complete is False


async def test_quota_drop_marks_the_result_incomplete() -> None:
    admission = FakeAdmission()
    gate = AdmittingGate(admission)
    gate.error = SearchFailed("quota")
    result = await note_search(
        FakeTitleExtractor(("Whiplash",)), gate=gate, admission=admission
    ).execute(NOTE, CONTEXT)
    assert result.complete is False


async def test_phase_timeout_marks_the_result_incomplete() -> None:
    never = asyncio.Event()

    class Hanging(FakeMovieCatalog):
        @override
        async def search_first_page(
            self, query: str
        ) -> tuple[MovieSearchCandidate, ...]:
            await never.wait()
            return ()

    result = await note_search(
        FakeTitleExtractor(("Slow",)), Hanging(), timeout=0.01
    ).execute(NOTE, CONTEXT)
    assert result == SearchMovieExtractResult(NOTE, (), ("Slow",), complete=False)


PHOTO = MoviePhoto(b"\xff\xd8\xff\xe0synthetic", "image/jpeg")


async def test_photo_runs_the_shared_title_phase() -> None:
    whiplash, parasite = (
        sample_movie(1, title="Whiplash"),
        sample_movie(2, title="Parasite"),
    )
    catalog = FakeMovieCatalog(pages={"Whiplash": (whiplash,), "Parasite": (parasite,)})
    extractor = FakeTitleExtractor(("Whiplash", "Parasite"))
    queue, admission = FakeMoviesQueue(), FakeAdmission()
    use_case: MovieExtractSearch = note_search(
        extractor, catalog, queue=queue, admission=admission
    )
    result = await use_case.execute(PHOTO, CONTEXT)
    assert result == SearchMovieExtractResult(
        None, (whiplash, parasite), ("Whiplash", "Parasite")
    )
    assert extractor.photos == [PHOTO]
    assert extractor.notes == []
    assert admission.budgets == ["llm_provider", "people_provider", "people_provider"]
    assert queue.batches == [result.movies]


async def test_photo_extraction_failure_is_provider_failure() -> None:
    admission = FakeAdmission()
    extractor = FakeTitleExtractor(error=RuntimeError("private model detail"))
    with pytest.raises(SearchFailed) as error:
        await note_search(extractor, admission=admission).execute(PHOTO, CONTEXT)
    assert error.value.category == "provider"
    assert admission.budgets == ["llm_provider"]
    assert extractor.photos == [PHOTO]


async def test_search_movie_extract_passes_guest_context_to_gate() -> None:
    gate = RecordingGate()
    admission = FakeAdmission()
    await SearchMovieExtract(
        FakeTitleExtractor(("Whiplash",)),
        admission,
        FakeClock(),
        FakeMovieCatalog((sample_movie(),)),
        gate,
        FakeMoviesQueue(),
    ).execute(NOTE, CONTEXT)
    assert gate.contexts == [CONTEXT]
