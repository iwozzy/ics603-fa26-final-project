from dataclasses import dataclass
from datetime import date
from typing import Literal, TypeGuard

from lumiere.domain.errors import TimelineFailed

type TimelineDirection = Literal["older", "newer"]
type TimelineMode = Literal["initial", "older", "newer", "future_boundary", "anchored"]
type TimelineCursorKind = Literal["row", "future_boundary"]

MAX_MOVIE_ID = 9007199254740991
MAX_TIMELINE_QUERY_LENGTH = 500


def valid_movie_id(value: object) -> TypeGuard[int]:
    return type(value) is int and 1 <= value <= MAX_MOVIE_ID


def normalize_timeline_query(raw: str | None) -> str | None:
    """Strip a storyline query; blank or over-long text is an invalid request."""
    if raw is None:
        return None
    if type(raw) is not str:
        raise TimelineFailed("invalid_request")
    query = raw.strip()
    if not 1 <= len(query) <= MAX_TIMELINE_QUERY_LENGTH:
        raise TimelineFailed("invalid_request")
    return query


@dataclass(frozen=True)
class MovieSummary:
    id: int
    title: str
    overview: str | None
    poster_image_url: str | None
    release_date: date


@dataclass(frozen=True)
class TimelinePosition:
    release_date: date
    id: int


@dataclass(frozen=True)
class TimelineRequest:
    limit: int = 20
    cursor: str | None = None
    direction: TimelineDirection | None = None
    anchor_date: date | None = None
    anchor_id: int | None = None
    q: str | None = None


@dataclass(frozen=True)
class TimelineSelection:
    mode: TimelineMode
    limit: int
    position: TimelinePosition | None = None
    boundary_date: date | None = None
    query_embedding: tuple[float, ...] | None = None


@dataclass(frozen=True)
class TimelineWindow:
    items: tuple[MovieSummary, ...]
    has_older: bool
    has_newer: bool
    as_of: date | None
    anchor_index: int | None


@dataclass(frozen=True)
class TimelinePage:
    items: tuple[MovieSummary, ...]
    older_cursor: str | None
    newer_cursor: str | None
    as_of: date | None
    anchor_index: int | None


@dataclass(frozen=True)
class TimelineCursor:
    kind: TimelineCursorKind
    release_date: date
    id: int | None = None
