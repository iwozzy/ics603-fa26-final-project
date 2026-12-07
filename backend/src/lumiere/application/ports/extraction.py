from typing import Protocol

from lumiere.domain.movie_photo import MoviePhoto


class MovieTitleExtractor(Protocol):
    async def extract_titles(self, note: str) -> tuple[str, ...]: ...

    async def extract_titles_from_photo(self, photo: MoviePhoto) -> tuple[str, ...]: ...
