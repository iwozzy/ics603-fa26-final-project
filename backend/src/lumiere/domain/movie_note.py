import re
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import islice

MAX_NOTE_TITLES = 20

# Mirrors the HTTP schema's non-blank rule so cleaned titles always serialize.
_VISIBLE = re.compile(r"[^\s﻿]")


@dataclass(frozen=True)
class ExtractedMovieTitle:
    title: str


@dataclass(frozen=True)
class SearchMovieNoteResult:
    query: str
    titles: tuple[ExtractedMovieTitle, ...]


def clean_extracted_titles(raw: Iterable[str]) -> tuple[ExtractedMovieTitle, ...]:
    stripped = (title.strip() for title in raw)
    visible = (title for title in stripped if _VISIBLE.search(title))
    return tuple(
        ExtractedMovieTitle(title) for title in islice(visible, MAX_NOTE_TITLES)
    )
