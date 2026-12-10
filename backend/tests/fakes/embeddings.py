from lumiere.adapters.outbound.clients.embeddings import (
    PydanticAITextEmbedder,
    build_text_embedder,
)


def synthetic_text_embedder() -> PydanticAITextEmbedder:
    """A real adapter pointed at an unroutable gateway, for lifecycle wiring only."""
    return build_text_embedder(
        "synthetic-embedding-model", "http://gateway.test/v1", "synthetic"
    )
