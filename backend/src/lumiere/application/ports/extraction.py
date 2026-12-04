from typing import Protocol


class MovieTitleExtractor(Protocol):
    async def extract_titles(self, note: str) -> tuple[str, ...]: ...
