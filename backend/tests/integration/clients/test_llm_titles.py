import base64
import json
from typing import Any

import httpx2
import pytest
from openai import AsyncOpenAI
from pydantic_ai import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from lumiere.adapters.outbound.clients.llm_titles import (
    EXTRACTION_INSTRUCTIONS,
    PHOTO_EXTRACTION_INSTRUCTIONS,
    PydanticAIMovieTitleExtractor,
    build_movie_title_extractor,
    build_photo_title_agent,
    build_title_agent,
)
from lumiere.application.ports.extraction import MovieTitleExtractor
from lumiere.domain.movie_photo import MoviePhoto

BASE_URL = "http://gw.test/v1"


def synthetic_client() -> AsyncOpenAI:
    return AsyncOpenAI(api_key="synthetic", base_url=BASE_URL)


def completion(content: str) -> dict[str, object]:
    return {
        "id": "synthetic",
        "object": "chat.completion",
        "created": 0,
        "model": "gpt-4.1-nano",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def test_instructions_are_verbatim() -> None:
    assert EXTRACTION_INSTRUCTIONS == (
        "Extract only movie titles from the supplied note.\n"
        "Remove commentary and use conventional title spelling. Return one title per\n"
        "movie, in first-occurrence order. Do not use catalog lookups or external tools.\n"
    )


async def test_agent_uses_instructions_settings_and_prompted_list() -> None:
    agent = build_title_agent("openai-chat:gpt-4.1-nano", synthetic_client())
    seen: list[AgentInfo] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info)
        return ModelResponse(
            parts=[TextPart('{"response": ["The Truman Show", "Whiplash"]}')]
        )

    with agent.override(model=FunctionModel(reply)):
        assert (await agent.run("note")).output == ["The Truman Show", "Whiplash"]
    [info] = seen
    assert info.instructions is not None
    assert info.instructions.startswith(EXTRACTION_INSTRUCTIONS.strip())
    assert info.model_settings is not None
    assert info.model_settings.get("request_timeout") == 20
    assert info.output_tools == []


@pytest.mark.parametrize(
    "model", ["openai:gpt-4.1-nano", "openai-chat:", "openai-chat: ", "gpt-4.1-nano"]
)
def test_agent_rejects_non_chat_models(model: str) -> None:
    with pytest.raises(ValueError):
        build_title_agent(model, synthetic_client())


async def test_extractor_posts_to_gateway() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        body = json.loads(request.content)
        assert body["model"] == "gpt-4.1-nano"
        assert "response_format" not in body
        assert "tools" not in body
        return httpx2.Response(
            200,
            json=completion(
                '{"response": ["The Truman Show", "Whiplash", "Parasite"]}'
            ),
        )

    extractor = build_movie_title_extractor(
        "openai-chat:gpt-4.1-nano",
        "openai-chat:photo-model",
        BASE_URL,
        "synthetic-key",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    port: MovieTitleExtractor = extractor
    assert isinstance(extractor, PydanticAIMovieTitleExtractor)
    try:
        assert await port.extract_titles(
            "> movies ive seen - the truman show - whiplash - parasite"
        ) == ("The Truman Show", "Whiplash", "Parasite")
    finally:
        await extractor.aclose()
    [request] = requests
    assert str(request.url) == "http://gw.test/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer synthetic-key"


async def test_extractor_does_not_retry_gateway_errors() -> None:
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(503, json={"error": {"message": "unavailable"}})

    extractor = build_movie_title_extractor(
        "openai-chat:gpt-4.1-nano",
        "openai-chat:photo-model",
        BASE_URL,
        "synthetic-key",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    try:
        with pytest.raises(Exception):  # noqa: B017 — any failure is sanitized upstream
            await extractor.extract_titles("note")
    finally:
        await extractor.aclose()
    assert calls == 1


async def test_extractor_propagates_malformed_output() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=completion("not json"))

    extractor = build_movie_title_extractor(
        "openai-chat:gpt-4.1-nano",
        "openai-chat:photo-model",
        BASE_URL,
        "synthetic-key",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    try:
        with pytest.raises(Exception):  # noqa: B017 — any failure is sanitized upstream
            await extractor.extract_titles("note")
    finally:
        await extractor.aclose()


JPEG_BYTES = b"\xff\xd8\xff\xe0" + bytes(range(256))
HEIC_BYTES = b"\0\0\0\x18ftypheic" + bytes(range(256))


def test_photo_instructions_match_eval() -> None:
    # Literal copy of BASELINE_INSTRUCTIONS in
    # evals/experiments/movie_title_photo_extraction.py (evals group not installed).
    assert PHOTO_EXTRACTION_INSTRUCTIONS == (
        "Extract only movie titles visible in the supplied photo.\n"
        "Remove commentary and use conventional title spelling. Return one title per\n"
        "movie, in first-occurrence reading order (left to right, top to bottom).\n"
        "Do not guess titles from unreadable fragments. Do not use catalog lookups\n"
        "or external tools.\n"
    )


async def test_photo_agent_uses_photo_instructions_and_settings() -> None:
    agent = build_photo_title_agent("openai-chat:photo-model", synthetic_client())
    seen: list[AgentInfo] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info)
        return ModelResponse(parts=[TextPart('{"response": ["Whiplash"]}')])

    with agent.override(model=FunctionModel(reply)):
        assert (await agent.run("photo")).output == ["Whiplash"]
    [info] = seen
    assert info.instructions is not None
    assert info.instructions.startswith(PHOTO_EXTRACTION_INSTRUCTIONS.strip())
    assert info.model_settings is not None
    assert info.model_settings.get("request_timeout") == 30
    assert info.output_tools == []


@pytest.mark.parametrize(
    "model", ["openai:gpt-4.1-nano", "openai-chat:", "openai-chat: ", "gpt-4.1-nano"]
)
def test_photo_agent_rejects_non_chat_models(model: str) -> None:
    with pytest.raises(ValueError):
        build_photo_title_agent(model, synthetic_client())


async def _photo_request(photo: MoviePhoto) -> tuple[tuple[str, ...], dict[str, Any]]:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(
            200, json=completion('{"response": ["Whiplash", "Parasite"]}')
        )

    extractor = build_movie_title_extractor(
        "openai-chat:text-model",
        "openai-chat:photo-model",
        BASE_URL,
        "synthetic-key",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    port: MovieTitleExtractor = extractor
    try:
        titles = await port.extract_titles_from_photo(photo)
    finally:
        await extractor.aclose()
    [body] = bodies
    return titles, body


def _image_urls(body: dict[str, Any]) -> list[str]:
    user = [m for m in body["messages"] if m["role"] == "user"][-1]
    return [
        part["image_url"]["url"]
        for part in user["content"]
        if isinstance(part, dict) and part.get("type") == "image_url"
    ]


async def test_photo_extractor_posts_image_to_gateway() -> None:
    titles, body = await _photo_request(MoviePhoto(JPEG_BYTES, "image/jpeg"))
    assert titles == ("Whiplash", "Parasite")
    assert body["model"] == "photo-model"
    assert _image_urls(body) == [
        "data:image/jpeg;base64," + base64.b64encode(JPEG_BYTES).decode()
    ]
    assert "response_format" not in body
    assert "tools" not in body


async def test_photo_extractor_sends_heic_unconverted() -> None:
    _, body = await _photo_request(MoviePhoto(HEIC_BYTES, "image/heic"))
    [url] = _image_urls(body)
    prefix, _, payload = url.partition(",")
    assert prefix == "data:image/heic;base64"
    assert base64.b64decode(payload) == HEIC_BYTES


async def test_text_extractor_still_uses_text_model() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, json=completion('{"response": ["Whiplash"]}'))

    extractor = build_movie_title_extractor(
        "openai-chat:text-model",
        "openai-chat:photo-model",
        BASE_URL,
        "synthetic-key",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    try:
        assert await extractor.extract_titles("note") == ("Whiplash",)
    finally:
        await extractor.aclose()
    assert [b["model"] for b in bodies] == ["text-model"]
