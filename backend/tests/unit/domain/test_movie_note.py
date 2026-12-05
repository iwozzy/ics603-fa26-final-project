import pytest

from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_note import (
    MAX_NOTE_TITLES,
    ExtractedMovieTitle,
    assemble_note_movies,
    clean_extracted_titles,
)
from tests.fakes.movie_search import sample_movie
from lumiere.domain.search import (
    MAX_MOVIE_QUERY_LENGTH,
    NOTE_QUERY_THRESHOLD,
    is_note_query,
    normalize_movie_query,
    normalize_query,
)


def test_policy_constants() -> None:
    assert MAX_MOVIE_QUERY_LENGTH == 2000
    assert NOTE_QUERY_THRESHOLD == 30
    assert MAX_NOTE_TITLES == 20


def test_movie_query_limit_is_2000_code_points() -> None:
    assert normalize_movie_query("  " + "é" * 2000 + " ") == "é" * 2000
    with pytest.raises(SearchFailed) as error:
        normalize_movie_query("é" * 2001)
    assert error.value.category == "invalid_query"
    with pytest.raises(SearchFailed):
        normalize_movie_query("   ")


def test_people_query_limit_unchanged() -> None:
    assert normalize_query("a" * 200) == "a" * 200
    with pytest.raises(SearchFailed):
        normalize_query("a" * 201)


@pytest.mark.parametrize(
    ("query", "expected"),
    [("a" * 30, False), ("a" * 31, True), ("🎬" * 30, False), ("🎬" * 31, True)],
)
def test_is_note_query_counts_code_points(query: str, expected: bool) -> None:
    assert is_note_query(query) is expected


def test_clean_extracted_titles() -> None:
    raw = [" The Truman Show ", "", "   ", "﻿", " ﻿\t", "Whiplash", "Whiplash"]
    raw += [f"T{i}" for i in range(30)]
    titles = clean_extracted_titles(raw)
    assert [t.title for t in titles[:4]] == [
        "The Truman Show",
        "Whiplash",
        "Whiplash",
        "T0",
    ]
    assert len(titles) == 20
    assert all(isinstance(t, ExtractedMovieTitle) for t in titles)


def test_clean_extracted_titles_accepts_any_iterable() -> None:
    assert clean_extracted_titles(iter(("Parasite",))) == (
        ExtractedMovieTitle("Parasite"),
    )
    assert clean_extracted_titles(()) == ()


def test_assemble_keeps_order_top_result_and_drops_misses() -> None:
    a, b, c = (
        sample_movie(1, title="A"),
        sample_movie(2, title="B"),
        sample_movie(3, title="C"),
    )
    assert assemble_note_movies([(a, b), None, (), (c,)]) == (a, c)


def test_assemble_dedupes_by_provider_id_first_wins() -> None:
    first, again = (
        sample_movie(5, title="Whiplash"),
        sample_movie(5, title="Whiplash (dup)"),
    )
    other = sample_movie(6)
    assert assemble_note_movies([(first,), (other,), (again,)]) == (first, other)


def test_assemble_empty() -> None:
    assert assemble_note_movies([]) == ()
    assert assemble_note_movies([None, ()]) == ()
