from collections.abc import Sequence

import httpx2
from openai import AsyncOpenAI
from pydantic_ai.embeddings import Embedder, EmbeddingSettings
from pydantic_ai.embeddings.openai import OpenAIEmbeddingModel
from pydantic_ai.providers.openai import OpenAIProvider

from lumiere.application.ports.embeddings import Embedding
from lumiere.domain.embeddings import EMBEDDING_DIMENSIONS
from lumiere.domain.errors import EmbeddingFailed


def _validated(vectors: Sequence[Sequence[float]], expected: int) -> list[Embedding]:
    if len(vectors) != expected:
        raise EmbeddingFailed("count_mismatch")
    result = [tuple(float(value) for value in vector) for vector in vectors]
    if any(len(vector) != EMBEDDING_DIMENSIONS for vector in result):
        raise EmbeddingFailed("dimension_mismatch")
    return result


class PydanticAITextEmbedder:
    def __init__(self, embedder: Embedder, client: AsyncOpenAI) -> None:
        self._embedder = embedder
        self._client = client

    async def embed_query(self, text: str) -> Embedding:
        result = await self._embedder.embed_query(text)
        [vector] = _validated(result.embeddings, 1)
        return vector

    async def embed_documents(self, texts: Sequence[str]) -> list[Embedding]:
        result = await self._embedder.embed_documents(list(texts))
        return _validated(result.embeddings, len(texts))

    async def aclose(self) -> None:
        await self._client.close()


def build_text_embedder(
    model: str,
    base_url: str,
    api_key: str,
    *,
    # The OpenAI SDK sends through its httpx2 fork; tests inject a mock transport.
    http_client: httpx2.AsyncClient | None = None,
) -> PydanticAITextEmbedder:
    client = AsyncOpenAI(
        base_url=base_url, api_key=api_key, max_retries=0, http_client=http_client
    )
    embedding_model = OpenAIEmbeddingModel(
        model, provider=OpenAIProvider(openai_client=client)
    )
    embedder = Embedder(
        embedding_model,
        settings=EmbeddingSettings(dimensions=EMBEDDING_DIMENSIONS),
        # Instrumented only as configure_observability sets for all embedders,
        # which never records query or overview text.
    )
    return PydanticAITextEmbedder(embedder, client)
