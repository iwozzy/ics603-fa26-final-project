import json
from collections.abc import Callable
from typing import Any

import pytest

pytest.importorskip(
    "pydantic_ai", reason="Install optional dependencies with --group evals"
)
pytest.importorskip(
    "pydantic_evals", reason="Install optional dependencies with --group evals"
)

import httpx2 as httpx
from openai import AsyncOpenAI
from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior
from pydantic_ai.settings import ModelSettings

from evals.harness import Variant
from evals.movie_title_text_extraction import build_agent, create_client


def completion(
    content: str = '{"response": ["Parasite", "PARASITE"]}',
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "synthetic",
            "object": "chat.completion",
            "created": 0,
            "model": "test-model",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": content},
                }
            ],
            "usage": {"prompt_tokens": 2, "completion_tokens": 2, "total_tokens": 4},
        },
    )


def mock_client(handler: Callable[[httpx.Request], httpx.Response]) -> AsyncOpenAI:
    return AsyncOpenAI(
        api_key="synthetic-test-value",
        base_url="https://provider.invalid/v1",
        max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


async def test_chat_request_preserves_variant() -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return completion()

    async with mock_client(respond) as client:
        agent = build_agent(
            model="openai-chat:test-model",
            instructions="my instructions",
            model_settings={"temperature": 0, "max_tokens": 512},
            client=client,
        )
        result = await agent.run("my note")
    assert result.output == ["Parasite", "PARASITE"]
    assert len(requests) == 1
    assert requests[0].url.path == "/v1/chat/completions"
    body = json.loads(requests[0].content)
    assert body["model"] == "test-model"
    assert body["temperature"] == 0
    assert body.get("max_tokens", body.get("max_completion_tokens")) == 512
    assert "my instructions" in json.dumps(body["messages"])
    assert {"role": "user", "content": "my note"} in body["messages"]
    assert not body.get("tools")
    assert "response_format" not in body


async def test_separate_runs_have_no_history() -> None:
    bodies: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return completion('{"response": ["first-output"]}')

    async with mock_client(respond) as client:
        agent = build_agent(
            model="openai-chat:test-model",
            instructions="extract",
            model_settings={},
            client=client,
        )
        await agent.run("first-note")
        await agent.run("second-note")
    assert len(bodies) == 2
    assert "first-note" not in json.dumps(bodies[1])
    assert "first-output" not in json.dumps(bodies[1])


@pytest.mark.parametrize(
    "content,status",
    [
        ("malformed", 200),
        ('{"title":"Parasite"}', 200),
        ('{"response": [7]}', 200),
        ('["Parasite"]', 200),
        ("unsupported setting", 400),
        ("rate limited", 429),
    ],
)
async def test_failures_are_not_retried(content: str, status: int) -> None:
    count = 0

    def respond(_: httpx.Request) -> httpx.Response:
        nonlocal count
        count += 1
        return (
            completion(content)
            if status == 200
            else httpx.Response(
                status, json={"error": {"message": content, "type": "test_error"}}
            )
        )

    async with mock_client(respond) as client:
        agent = build_agent(
            model="openai-chat:test-model",
            instructions="extract",
            model_settings={},
            client=client,
        )
        with pytest.raises((UnexpectedModelBehavior, ModelHTTPError)):
            await agent.run("note")
    assert count == 1


async def test_client_uses_explicit_endpoint_and_no_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-test-value")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://provider.invalid/v1")
    client = create_client()
    async with client:
        assert str(client.base_url) == "https://provider.invalid/v1/"
        assert client.max_retries == 0
    assert client.is_closed()


async def test_variant_snapshots_settings() -> None:
    custom = [1]
    settings: ModelSettings = {"temperature": 0, "extra_body": {"custom": custom}}
    variant = Variant("one", "openai-chat:test-model", "extract", settings)
    settings["temperature"] = 1
    custom.append(2)
    exposed = variant.model_settings
    exposed["temperature"] = 3
    assert variant.model_settings == {"temperature": 0, "extra_body": {"custom": [1]}}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"name": " "},
        {"model": ""},
        {"instructions": " "},
        {"model": "openai:gpt-4.1-nano"},
        {"model": "openai-chat:"},
        {"model": "openai-chat: "},
    ],
)
def test_invalid_variant(kwargs: dict[str, str]) -> None:
    values = {
        "name": "baseline",
        "model": "openai-chat:test-model",
        "instructions": "extract",
    } | kwargs
    with pytest.raises(ValueError):
        Variant(values["name"], values["model"], values["instructions"])


@pytest.mark.parametrize(
    "settings",
    [
        {"max_retries": 1},
        {"top_k": 2},
        {"extra_body": {"model": "actual"}},
        {"extra_headers": {"X-Synthetic-Tag": "probe"}},
    ],
)
async def test_factory_rejects_settings_that_break_experiment_contract(
    settings: Any,
) -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(429, json={"error": {"message": "synthetic"}})

    async with mock_client(respond) as client:
        with pytest.raises(ValueError):
            agent = build_agent(
                model="openai-chat:declared",
                instructions="extract",
                model_settings=settings,
                client=client,
            )
            await agent.run("note")
    assert requests == []
