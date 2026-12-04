import asyncio
from uuid import uuid4

import pytest

from lumiere.application.ports.search import MovieNoteSearch
from lumiere.application.use_cases.search_movie_note import SearchMovieNote
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_note import ExtractedMovieTitle, SearchMovieNoteResult
from tests.fakes.movie_note import FakeTitleExtractor
from tests.fakes.search import FakeAdmission, FakeClock

CONTEXT = GuestContext(uuid4(), "synthetic-ip")
NOTE = "> movies ive seen - the truman show - whiplash — sooo stressful - parasite"


async def test_note_search_charges_llm_budget_and_truncates() -> None:
    extractor = FakeTitleExtractor(tuple(f"T{i}" for i in range(25)))
    admission = FakeAdmission()
    use_case: MovieNoteSearch = SearchMovieNote(extractor, admission, FakeClock())
    result = await use_case.execute("  " + NOTE + " ", CONTEXT)
    assert isinstance(result, SearchMovieNoteResult)
    assert result.query == NOTE
    assert len(result.titles) == 20
    assert result.titles[0] == ExtractedMovieTitle("T0")
    assert result.titles[-1] == ExtractedMovieTitle("T19")
    assert admission.budgets == ["llm_provider"]
    assert extractor.notes == [NOTE]


async def test_blank_titles_are_dropped_and_duplicates_kept() -> None:
    extractor = FakeTitleExtractor((" Whiplash ", "", "﻿", "Whiplash"))
    result = await SearchMovieNote(extractor, FakeAdmission(), FakeClock()).execute(
        NOTE, CONTEXT
    )
    assert [t.title for t in result.titles] == ["Whiplash", "Whiplash"]


async def test_empty_extraction_is_an_empty_result() -> None:
    result = await SearchMovieNote(
        FakeTitleExtractor(), FakeAdmission(), FakeClock()
    ).execute(NOTE, CONTEXT)
    assert result == SearchMovieNoteResult(NOTE, ())


@pytest.mark.parametrize(
    "error", [RuntimeError("synthetic note text"), TimeoutError(), ValueError()]
)
async def test_extractor_failure_is_sanitized_and_charge_kept(
    error: Exception,
) -> None:
    admission = FakeAdmission()
    with pytest.raises(SearchFailed) as raised:
        await SearchMovieNote(
            FakeTitleExtractor(error=error), admission, FakeClock()
        ).execute(NOTE, CONTEXT)
    assert raised.value.category == "provider"
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__ is True
    assert admission.admissions == 1


async def test_cancellation_propagates() -> None:
    admission = FakeAdmission()
    with pytest.raises(asyncio.CancelledError):
        await SearchMovieNote(
            FakeTitleExtractor(error=asyncio.CancelledError()), admission, FakeClock()
        ).execute(NOTE, CONTEXT)
    assert admission.admissions == 1


async def test_quota_rejection_skips_extraction() -> None:
    extractor = FakeTitleExtractor(("Whiplash",))
    with pytest.raises(SearchFailed) as raised:
        await SearchMovieNote(
            extractor, FakeAdmission(error=SearchFailed("quota")), FakeClock()
        ).execute(NOTE, CONTEXT)
    assert raised.value.category == "quota"
    assert extractor.notes == []


@pytest.mark.parametrize("query", ["   ", "é" * 2001])
async def test_invalid_query_skips_admission_and_extraction(query: str) -> None:
    admission, extractor = FakeAdmission(), FakeTitleExtractor()
    with pytest.raises(SearchFailed, match="invalid_query"):
        await SearchMovieNote(extractor, admission, FakeClock()).execute(query, CONTEXT)
    assert admission.admissions == 0
    assert extractor.notes == []
