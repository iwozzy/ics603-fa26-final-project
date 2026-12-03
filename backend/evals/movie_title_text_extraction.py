"""Typed extraction over plain OpenAI-compatible Chat Completions."""
import os
from copy import deepcopy

from openai import AsyncOpenAI
from pydantic_ai import Agent, PromptedOutput
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

BASELINE_INSTRUCTIONS = """Extract only movie titles from the supplied note.
Remove commentary and use conventional title spelling. Return one title per
movie, in first-occurrence order. Do not use catalog lookups or external tools.
"""


def create_client() -> AsyncOpenAI:
    return AsyncOpenAI(base_url=os.environ.get("OPENAI_BASE_URL"), max_retries=0)


def build_agent(*, model: str, instructions: str, model_settings: ModelSettings, client: AsyncOpenAI) -> Agent[None, list[str]]:
    prefix, separator, model_id = model.partition(":")
    if prefix != "openai-chat" or not separator or not model_id.strip():
        raise ValueError("Models must use openai-chat:<model-id>")
    # An explicit profile prevents model-name inference from silently dropping
    # unsupported settings or enabling optional JSON response-format constraints.
    chat = OpenAIChatModel(model_id, provider=OpenAIProvider(openai_client=client), profile=OpenAIModelProfile(supports_json_object_output=False, supports_json_schema_output=False))
    return Agent(chat, output_type=PromptedOutput(list[str]), instructions=instructions, model_settings=deepcopy(model_settings), retries=0)
