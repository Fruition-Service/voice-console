"""OpenAI embeddings (ADR-024). Implements contracts.Embedder."""

from collections.abc import Sequence
from typing import Literal

import httpx

from voice_orchestrator.settings import Settings

VECTOR_DIMENSIONS = 1536  # the knowledge_chunks.embedding column (migration 0006)


class EmbeddingError(RuntimeError):
    pass


class OpenAIEmbedder:
    def __init__(self, api_key: str, model: str, dimensions: int, base_url: str) -> None:
        self.api_key = api_key
        self.model = model
        self.dimensions = dimensions
        self.base_url = base_url.rstrip("/")

    async def embed(
        self,
        texts: Sequence[str],
        *,
        input_type: Literal["document", "query"],
        timeout_s: float = 20.0,
    ) -> list[list[float]]:
        # OpenAI has no input_type; it is part of the contract for providers that do.
        if not texts:
            return []
        try:
            async with httpx.AsyncClient(timeout=timeout_s) as client:
                resp = await client.post(
                    f"{self.base_url}/embeddings",
                    json={"model": self.model, "input": list(texts)},
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
            resp.raise_for_status()
            data = sorted(resp.json()["data"], key=lambda d: d["index"])
            vectors = [[float(x) for x in d["embedding"]] for d in data]
        except httpx.HTTPStatusError as exc:
            raise EmbeddingError(f"embedding API returned {exc.response.status_code}") from exc
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
            raise EmbeddingError(f"embedding request failed: {type(exc).__name__}") from exc
        if any(len(v) != self.dimensions for v in vectors):
            raise EmbeddingError("embedding size does not match the configured dimensions")
        return vectors


def embedder_from_settings(settings: Settings) -> tuple[OpenAIEmbedder | None, str | None]:
    """The embedder, or None with the reason vector search is off (keyword search is used)."""
    if settings.embedding_api_key is None:
        return None, "EMBEDDING_API_KEY is not set"
    if not settings.embedding_model.startswith("text-embedding-"):
        return None, f"EMBEDDING_MODEL {settings.embedding_model!r} is not an OpenAI model"
    if settings.embedding_dimensions != VECTOR_DIMENSIONS:
        return None, f"EMBEDDING_DIMENSIONS must be {VECTOR_DIMENSIONS}"
    return (
        OpenAIEmbedder(
            settings.embedding_api_key.get_secret_value(),
            settings.embedding_model,
            settings.embedding_dimensions,
            settings.embedding_api_base,
        ),
        None,
    )
