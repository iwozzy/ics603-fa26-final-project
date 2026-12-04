class FakeTitleExtractor:
    def __init__(
        self, titles: tuple[str, ...] = (), error: BaseException | None = None
    ) -> None:
        self.titles = titles
        self.error = error
        self.notes: list[str] = []

    async def extract_titles(self, note: str) -> tuple[str, ...]:
        self.notes.append(note)
        if self.error is not None:
            raise self.error
        return self.titles
