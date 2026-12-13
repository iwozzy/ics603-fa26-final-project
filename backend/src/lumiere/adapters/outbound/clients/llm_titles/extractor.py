"""Movie title extraction over an OpenAI-compatible Chat Completions gateway."""

import httpx2
from openai import AsyncOpenAI
from pydantic_ai import Agent, BinaryContent, PromptedOutput
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

from lumiere.domain.movie_photo import MoviePhoto

# Owner-approved wording; keep in step with evals/movie_title_text_extraction.py.
EXTRACTION_INSTRUCTIONS = """Extract only movie titles from the supplied note.
Remove commentary and use conventional title spelling. Return one title per
movie, in first-occurrence order. Do not use catalog lookups or external tools.
"""

# Owner-approved wording; keep in step with BASELINE_INSTRUCTIONS in
# evals/experiments/movie_title_photo_extraction.py.
PHOTO_EXTRACTION_INSTRUCTIONS = """Extract only movie titles visible in the supplied photo.
Remove commentary and use conventional title spelling. Return one title per
movie, in first-occurrence reading order (left to right, top to bottom).
Do not guess titles from unreadable fragments. Do not use catalog lookups
or external tools.
"""

# Pydantic AI's whole-request deadline, transport retries included.
REQUEST_TIMEOUT_SECONDS = 20
# Photo extraction takes longer than text extraction.
PHOTO_REQUEST_TIMEOUT_SECONDS = 30


def build_title_agent(
    model: str,
    client: AsyncOpenAI,
    *,
    instructions: str = EXTRACTION_INSTRUCTIONS,
    request_timeout: float = REQUEST_TIMEOUT_SECONDS,
) -> Agent[None, list[str]]:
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
        instructions=instructions,
        model_settings=ModelSettings(request_timeout=request_timeout),
        retries=0,
    )


def build_photo_title_agent(model: str, client: AsyncOpenAI) -> Agent[None, list[str]]:
    return build_title_agent(
        model,
        client,
        instructions=PHOTO_EXTRACTION_INSTRUCTIONS,
        request_timeout=PHOTO_REQUEST_TIMEOUT_SECONDS,
    )


class PydanticAIMovieTitleExtractor:
    def __init__(
        self,
        agent: Agent[None, list[str]],
        photo_agent: Agent[None, list[str]],
        client: AsyncOpenAI,
    ) -> None:
        self._agent = agent
        self._photo_agent = photo_agent
        self._client = client

    async def extract_titles(self, note: str) -> tuple[str, ...]:
        result = await self._agent.run(note)
        return tuple(result.output)

    async def extract_titles_from_photo(self, photo: MoviePhoto) -> tuple[str, ...]:
        # The image is the whole user prompt; the instructions say what to do.
        result = await self._photo_agent.run(
            [BinaryContent(data=photo.data, media_type=photo.media_type)]
        )
        return tuple(result.output)

    @property
    def client(self) -> AsyncOpenAI:
        """The shared gateway client, for sibling agents; closed by ``aclose``."""
        return self._client

    async def aclose(self) -> None:
        await self._client.close()


def build_movie_title_extractor(
    model: str,
    photo_model: str,
    base_url: str,
    api_key: str,
    *,
    # The OpenAI SDK sends through its httpx2 fork; tests inject a mock transport.
    http_client: httpx2.AsyncClient | None = None,
) -> PydanticAIMovieTitleExtractor:
    client = AsyncOpenAI(
        base_url=base_url, api_key=api_key, max_retries=0, http_client=http_client
    )
    # One client serves both agents, so aclose closes it once.
    return PydanticAIMovieTitleExtractor(
        build_title_agent(model, client),
        build_photo_title_agent(photo_model, client),
        client,
    )
