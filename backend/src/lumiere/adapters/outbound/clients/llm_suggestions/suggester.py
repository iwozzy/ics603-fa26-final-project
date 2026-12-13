"""Movie suggestions over the same OpenAI-compatible gateway as title extraction."""

from openai import AsyncOpenAI
from pydantic_ai import Agent

from lumiere.adapters.outbound.clients.llm_titles import build_title_agent

# Owner-approved wording; keep in step with BASELINE_INSTRUCTIONS in
# evals/experiments/movie_suggestions.py.
SUGGESTION_INSTRUCTIONS = """Help the user discover new movies to watch.
Take into account the cast & crew they are following, the movies they've seen,
and the movies they've saved to their watchlist, supplied as JSON.
Suggest exactly 3 distinct movies that fit their interests while allowing for
discovery. Exclude every movie in their seen and watchlist lists.
Return only the movie titles in the required output schema, without commentary.
"""

SUGGESTION_REQUEST_TIMEOUT_SECONDS = 20


def build_suggestion_agent(model: str, client: AsyncOpenAI) -> Agent[None, list[str]]:
    return build_title_agent(
        model,
        client,
        instructions=SUGGESTION_INSTRUCTIONS,
        request_timeout=SUGGESTION_REQUEST_TIMEOUT_SECONDS,
    )


class PydanticAIMovieSuggester:
    """Has no ``aclose``: the title extractor owns and closes the shared client."""

    def __init__(self, agent: Agent[None, list[str]]) -> None:
        self._agent = agent

    async def suggest_titles(self, prompt: str) -> tuple[str, ...]:
        result = await self._agent.run(prompt)
        return tuple(result.output)


def build_movie_suggester(model: str, client: AsyncOpenAI) -> PydanticAIMovieSuggester:
    return PydanticAIMovieSuggester(build_suggestion_agent(model, client))
