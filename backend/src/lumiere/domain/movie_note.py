import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import islice

from lumiere.domain.movie_search import MovieSearchCandidate
from lumiere.domain.people import CatalogProvider

MAX_NOTE_TITLES = 20
MAX_SEARCHED_TITLES = 7

# Mirrors the HTTP schema's non-blank rule so cleaned titles always serialize.
_VISIBLE = re.compile(r"[^\s﻿]")


@dataclass(frozen=True)
class SearchMovieExtractResult:
    query: str | None  # None for a photo search
    movies: tuple[MovieSearchCandidate, ...]
    extracted_titles: tuple[str, ...]
    # False when a title dropped out for a transient reason (provider failure,
    # quota, gate refusal or the phase deadline), so a retry may answer better.
    complete: bool = True


def clean_extracted_titles(raw: Iterable[str]) -> tuple[str, ...]:
    stripped = (title.strip() for title in raw)
    visible = (title for title in stripped if _VISIBLE.search(title))
    return tuple(islice(visible, MAX_NOTE_TITLES))


def assemble_note_movies(
    pages: Sequence[tuple[MovieSearchCandidate, ...] | None],
) -> tuple[MovieSearchCandidate, ...]:
    """Top result of each searched title, in title order, without repeats.

    ``None`` marks a title that dropped out; an empty page is a miss.
    """
    seen: set[tuple[CatalogProvider, int]] = set()
    rows: list[MovieSearchCandidate] = []
    for page in pages:
        if not page:
            continue
        top = page[0]
        key = (top.provider, top.provider_id)
        if key not in seen:
            seen.add(key)
            rows.append(top)
    return tuple(rows)
