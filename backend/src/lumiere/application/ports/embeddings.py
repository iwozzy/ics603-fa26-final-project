from collections.abc import Sequence
from typing import Protocol

type Embedding = tuple[float, ...]


class TextEmbedder(Protocol):
    async def embed_query(self, text: str) -> Embedding: ...

    async def embed_documents(self, texts: Sequence[str]) -> list[Embedding]: ...
