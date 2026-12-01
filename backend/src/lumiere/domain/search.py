from lumiere.domain.errors import SearchFailed


def normalize_query(raw_query: str) -> str:
    query = raw_query.strip()
    if not 1 <= len(query) <= 200:
        raise SearchFailed("invalid_query")
    return query
