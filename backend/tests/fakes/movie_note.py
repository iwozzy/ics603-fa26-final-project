from lumiere.adapters.outbound.clients.llm_titles import (
    PydanticAIMovieTitleExtractor,
    build_movie_title_extractor,
)
from lumiere.domain.movie_photo import MoviePhoto


class FakeTitleExtractor:
    def __init__(
        self, titles: tuple[str, ...] = (), error: BaseException | None = None
    ) -> None:
        self.titles = titles
        self.error = error
        self.notes: list[str] = []
        self.photos: list[MoviePhoto] = []

    async def extract_titles(self, note: str) -> tuple[str, ...]:
        self.notes.append(note)
        if self.error is not None:
            raise self.error
        return self.titles

    async def extract_titles_from_photo(self, photo: MoviePhoto) -> tuple[str, ...]:
        self.photos.append(photo)
        if self.error is not None:
            raise self.error
        return self.titles


def synthetic_title_extractor() -> PydanticAIMovieTitleExtractor:
    """A real adapter pointed at an unroutable gateway, for lifecycle wiring only."""
    return build_movie_title_extractor(
        "openai-chat:synthetic-model",
        "openai-chat:synthetic-photo-model",
        "http://gateway.test/v1",
        "synthetic",
    )
