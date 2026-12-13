import json

import httpx2
import pytest
from openai import AsyncOpenAI

from lumiere.adapters.outbound.clients.llm_suggestions import (
    SUGGESTION_INSTRUCTIONS,
    build_movie_suggester,
)
from lumiere.application.ports.suggestion import MovieSuggester

BASE_URL = "http://gw.test/v1"
PROMPT = '{"following":["Zoë"],"watchlist":["Gravity"],"seen":[]}'


def completion(content: str) -> dict[str, object]:
    return {
        "id": "synthetic",
        "object": "chat.completion",
        "created": 0,
        "model": "gpt-oss-120b",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def client_for(handler: httpx2.MockTransport) -> AsyncOpenAI:
    return AsyncOpenAI(
        base_url=BASE_URL,
        api_key="synthetic-key",
        max_retries=0,
        http_client=httpx2.AsyncClient(transport=handler),
    )


def test_instructions_match_eval() -> None:
    # Literal copy of BASELINE_INSTRUCTIONS in
    # evals/experiments/movie_suggestions.py (evals group not installed).
    assert SUGGESTION_INSTRUCTIONS == (
        "Help the user discover new movies to watch.\n"
        "Take into account the cast & crew they are following, the movies they've seen,\n"
        "and the movies they've saved to their watchlist, supplied as JSON.\n"
        "Suggest exactly 3 distinct movies that fit their interests while allowing for\n"
        "discovery. Exclude every movie in their seen and watchlist lists.\n"
        "Return only the movie titles in the required output schema, without commentary.\n"
    )


async def test_prompt_sent_as_user_message_and_titles_parsed() -> None:
    bodies: list[dict[str, object]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, json=completion('{"response": ["A", "B", "C"]}'))

    client = client_for(httpx2.MockTransport(handler))
    suggester: MovieSuggester = build_movie_suggester(
        "openai-chat:gpt-oss-120b", client
    )
    try:
        assert await suggester.suggest_titles(PROMPT) == ("A", "B", "C")
    finally:
        await client.close()
    [body] = bodies
    assert body["model"] == "gpt-oss-120b"
    assert "response_format" not in body
    assert "tools" not in body
    messages = body["messages"]
    assert isinstance(messages, list)
    user = [m for m in messages if m["role"] == "user"]
    assert user[-1]["content"] == PROMPT
    system = "\n".join(
        str(m["content"]) for m in messages if m["role"] in ("system", "developer")
    )
    assert SUGGESTION_INSTRUCTIONS.strip() in system


async def test_no_retry_on_bad_output() -> None:
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(200, json=completion("not json"))

    client = client_for(httpx2.MockTransport(handler))
    try:
        with pytest.raises(Exception):  # noqa: B017 — any failure is sanitized upstream
            await build_movie_suggester(
                "openai-chat:gpt-oss-120b", client
            ).suggest_titles(PROMPT)
    finally:
        await client.close()
    assert calls == 1


@pytest.mark.parametrize(
    "model", ["gpt-oss-120b", "openai:gpt-oss-120b", "openai-chat:", "openai-chat: "]
)
def test_rejects_non_openai_chat_model(model: str) -> None:
    with pytest.raises(ValueError):
        build_movie_suggester(
            model, AsyncOpenAI(api_key="synthetic", base_url=BASE_URL)
        )
