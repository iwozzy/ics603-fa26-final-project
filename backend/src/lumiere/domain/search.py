from lumiere.domain.errors import SearchFailed

MAX_MOVIE_QUERY_LENGTH = 2000
NOTE_QUERY_THRESHOLD = 30


def normalize_query(raw_query: str) -> str:
    query = raw_query.strip()
    if not 1 <= len(query) <= 200:
        raise SearchFailed("invalid_query")
    return query


def normalize_movie_query(raw_query: str) -> str:
    query = raw_query.strip()
    if not 1 <= len(query) <= MAX_MOVIE_QUERY_LENGTH:
        raise SearchFailed("invalid_query")
    return query


def is_note_query(query: str) -> bool:
    """A normalized movie query longer than the threshold is a pasted note."""
    return len(query) > NOTE_QUERY_THRESHOLD
