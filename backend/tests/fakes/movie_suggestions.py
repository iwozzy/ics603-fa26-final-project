class FakeMovieSuggester:
    def __init__(
        self, titles: tuple[str, ...] = (), *, error: Exception | None = None
    ) -> None:
        self.titles = titles
        self.error = error
        self.prompts: list[str] = []

    async def suggest_titles(self, prompt: str) -> tuple[str, ...]:
        self.prompts.append(prompt)
        if self.error is not None:
            raise self.error
        return self.titles
