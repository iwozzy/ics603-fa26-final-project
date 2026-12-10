import json

import httpx2
import pytest

from lumiere.adapters.outbound.clients.embeddings import build_text_embedder
from lumiere.application.ports.embeddings import TextEmbedder
from lumiere.domain.errors import EmbeddingFailed

BASE_URL = "http://gw.test/v1"
MODEL = "fixture-embedding-model"


def vector(seed: int, length: int = 1536) -> list[float]:
    return [float(seed)] + [0.0] * (length - 1)


def response(vectors: list[list[float]]) -> dict[str, object]:
    return {
        "object": "list",
        "data": [
            {"object": "embedding", "index": index, "embedding": values}
            for index, values in enumerate(vectors)
        ],
        "model": MODEL,
        "usage": {"prompt_tokens": 1, "total_tokens": 1},
    }


def embedder_replying(
    vectors: list[list[float]] | None = None, *, status: int = 200
) -> tuple[TextEmbedder, list[httpx2.Request]]:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if status != 200:
            return httpx2.Response(status, json={"error": {"message": "unavailable"}})
        return httpx2.Response(200, json=response(vectors or []))

    embedder = build_text_embedder(
        MODEL,
        BASE_URL,
        "synthetic",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    return embedder, requests


async def test_documents_send_one_request_with_model_dimensions_and_all_inputs() -> (
    None
):
    embedder, requests = embedder_replying([vector(1), vector(2)])
    result = await embedder.embed_documents(["a", "b"])
    [request] = requests
    assert request.method == "POST"
    assert request.url.path == "/v1/embeddings"
    body = json.loads(request.content)
    assert body["model"] == MODEL
    assert body["dimensions"] == 1536
    assert body["input"] == ["a", "b"]
    assert result == [tuple(vector(1)), tuple(vector(2))]
    assert all(isinstance(item, tuple) for item in result)


async def test_query_returns_one_vector() -> None:
    embedder, requests = embedder_replying([vector(3)])
    assert await embedder.embed_query("a pilot trains a team") == tuple(vector(3))
    [request] = requests
    assert json.loads(request.content)["input"] in (
        "a pilot trains a team",
        ["a pilot trains a team"],
    )


@pytest.mark.parametrize(
    ("vectors", "inputs"),
    [([vector(1, 1535), vector(2)], ["a", "b"]), ([vector(1)], ["a", "b"])],
)
async def test_wrong_dimension_or_count_raises_embedding_failed(
    vectors: list[list[float]], inputs: list[str]
) -> None:
    embedder, _ = embedder_replying(vectors)
    with pytest.raises(EmbeddingFailed):
        await embedder.embed_documents(inputs)


async def test_wrong_query_dimension_raises_embedding_failed() -> None:
    embedder, _ = embedder_replying([vector(1, 1535)])
    with pytest.raises(EmbeddingFailed):
        await embedder.embed_query("a")


async def test_provider_error_status_raises_without_retry() -> None:
    embedder, requests = embedder_replying(status=500)
    with pytest.raises(Exception):  # noqa: B017 - any provider error surfaces
        await embedder.embed_documents(["a"])
    assert len(requests) == 1
