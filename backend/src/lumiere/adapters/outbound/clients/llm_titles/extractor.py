"""Movie title extraction over an OpenAI-compatible Chat Completions gateway."""

import httpx2
from openai import AsyncOpenAI
from pydantic_ai import Agent, PromptedOutput
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

# Owner-approved wording; keep in step with evals/movie_title_text_extraction.py.
EXTRACTION_INSTRUCTIONS = """Extract only movie titles from the supplied note.
Remove commentary and use conventional title spelling. Return one title per
movie, in first-occurrence order. Do not use catalog lookups or external tools.
"""

# Pydantic AI's whole-request deadline, transport retries included.
REQUEST_TIMEOUT_SECONDS = 20


def build_title_agent(model: str, client: AsyncOpenAI) -> Agent[None, list[str]]:
    prefix, separator, model_id = model.partition(":")
    if prefix != "openai-chat" or not separator or not model_id.strip():
        raise ValueError("Models must use openai-chat:<model-id>")
    # An explicit profile keeps prompted output from switching to provider JSON modes.
    chat = OpenAIChatModel(
        model_id,
        provider=OpenAIProvider(openai_client=client),
        profile=OpenAIModelProfile(
            supports_json_object_output=False, supports_json_schema_output=False
        ),
    )
    return Agent(
        chat,
        output_type=PromptedOutput(list[str]),
        instructions=EXTRACTION_INSTRUCTIONS,
        model_settings=ModelSettings(request_timeout=REQUEST_TIMEOUT_SECONDS),
        retries=0,
    )


class PydanticAIMovieTitleExtractor:
    def __init__(self, agent: Agent[None, list[str]], client: AsyncOpenAI) -> None:
        self._agent = agent
        self._client = client

    async def extract_titles(self, note: str) -> tuple[str, ...]:
        result = await self._agent.run(note)
        return tuple(result.output)

    async def aclose(self) -> None:
        await self._client.close()


def build_movie_title_extractor(
    model: str,
    base_url: str,
    api_key: str,
    *,
    # The OpenAI SDK sends through its httpx2 fork; tests inject a mock transport.
    http_client: httpx2.AsyncClient | None = None,
) -> PydanticAIMovieTitleExtractor:
    client = AsyncOpenAI(
        base_url=base_url, api_key=api_key, max_retries=0, http_client=http_client
    )
    return PydanticAIMovieTitleExtractor(build_title_agent(model, client), client)
