"""Shared evaluation models over gateway-compatible Chat Completions."""

import os
from copy import deepcopy
from typing import Literal

from openai import AsyncOpenAI, DefaultAsyncHttpxClient
from openai.types.chat.completion_create_params import CompletionCreateParamsBase
from pydantic_ai import Agent, PromptedOutput, ToolOutput
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

from evals.costs import GatewayCostChatModel, capture_gateway_cost

OutputMode = Literal["prompted", "tool"]


def create_client() -> AsyncOpenAI:
    return AsyncOpenAI(
        base_url=os.environ.get("OPENAI_BASE_URL"),
        max_retries=0,
        http_client=DefaultAsyncHttpxClient(
            event_hooks={"response": [capture_gateway_cost]}
        ),
    )


def build_agent(
    *,
    model: str,
    instructions: str,
    model_settings: ModelSettings,
    client: AsyncOpenAI,
    output_mode: OutputMode = "prompted",
) -> Agent[None, list[str]]:
    validate_output_mode(output_mode)
    validate_model_settings(model_settings)
    chat = build_model(model=model, client=client, output_mode=output_mode)
    return Agent(
        chat,
        output_type=(
            ToolOutput(list[str])
            if output_mode == "tool"
            else PromptedOutput(list[str])
        ),
        instructions=instructions,
        model_settings=deepcopy(model_settings),
        retries=0,
    )


def validate_model_name(model: str) -> str:
    prefix, separator, model_id = model.partition(":")
    if prefix != "openai-chat" or not separator or not model_id.strip():
        raise ValueError("Models must use openai-chat:<model-id>")
    return model_id


def build_model(
    *, model: str, client: AsyncOpenAI, output_mode: OutputMode = "tool"
) -> GatewayCostChatModel:
    validate_output_mode(output_mode)
    model_id = validate_model_name(model)
    # An explicit profile prevents model-name inference from silently dropping
    # unsupported settings or enabling optional JSON response-format constraints.
    return GatewayCostChatModel(
        model_id,
        provider=OpenAIProvider(openai_client=client),
        profile=OpenAIModelProfile(
            supports_json_object_output=False,
            supports_json_schema_output=False,
            default_structured_output_mode=output_mode,
        ),
    )


def validate_output_mode(output_mode: OutputMode) -> None:
    if output_mode not in ("prompted", "tool"):
        raise ValueError("Evaluation output mode must be 'prompted' or 'tool'")


def validate_model_settings(settings: ModelSettings) -> None:
    """Reject settings that would change attribution or the fixed request policy."""
    retries = settings.get("max_retries", 0)
    if type(retries) is not int or retries != 0:
        raise ValueError("Evaluation SDK retries must be zero")
    if "extra_headers" in settings:
        raise ValueError(
            "Provider headers must be configured externally, outside variant metadata"
        )
    unsupported = set(settings) - OpenAIChatModelSettings.__annotations__.keys()
    unsupported.update(set(settings) & OpenAIChatModel.unsupported_settings)
    unsupported.update(
        set(settings)
        & {"tool_choice", "parallel_tool_calls", "openai_continuous_usage_stats"}
    )
    if unsupported:
        raise ValueError(
            f"Settings unsupported by this evaluation mode: {sorted(unsupported)}"
        )
    # The SDK merges extra_body over its generated request. Only provider-specific
    # extension fields belong here; standard Chat fields must use typed settings.
    reserved = CompletionCreateParamsBase.__annotations__.keys() | {"stream"}
    extra_body = settings.get("extra_body", {})
    if not isinstance(extra_body, dict):
        raise ValueError("extra_body must be a JSON object")  # noqa: TRY004 — configuration validation
    if set(extra_body) & reserved:
        raise ValueError(
            "extra_body must not override standard Chat Completions request fields"
        )
