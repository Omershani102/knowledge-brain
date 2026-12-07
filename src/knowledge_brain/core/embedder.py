"""Turning texts into embeddings.

The rest of the code depends on the Embedder protocol, not on Voyage, so tests can
pass a fake that returns fixed vectors (or fails on purpose) at no cost.
"""

import time
from typing import Any, Literal, Protocol

import voyageai

from knowledge_brain.core.call_log import CallLog, CallRecord
from knowledge_brain.core.config import get_settings

# Voyage embeds a stored text as a 'document' and a search text as a 'query',
# so a question lands close to the passage that answers it, not to similar questions.
InputType = Literal["document", "query"]

# voyage-3.5 list price, USD per million tokens. The first 200M tokens are free,
# so the logged cost is what it would cost, not what we pay.
VOYAGE_USD_PER_MILLION_TOKENS = 0.06


class Embedder(Protocol):
    def embed(
        self, texts: list[str], input_type: InputType, *, step: str, change_id: str | None = None
    ) -> list[list[float]]: ...


class VoyageEmbedder:
    def __init__(self, client: Any, log: CallLog, model: str, dimensions: int) -> None:
        # The client is passed in (not built here) so tests can hand in a stand-in.
        self._client = client
        self._log = log
        self._model = model
        self._dimensions = dimensions

    def embed(
        self, texts: list[str], input_type: InputType, *, step: str, change_id: str | None = None
    ) -> list[list[float]]:
        # Log a summary, not the full texts: enough to see what was sent.
        summary = {"count": len(texts), "input_type": input_type, "first": texts[0][:80] if texts else ""}
        start = time.perf_counter()
        try:
            result = self._client.embed(
                texts, model=self._model, input_type=input_type, output_dimension=self._dimensions
            )
        except Exception as exc:
            self._log.record(
                CallRecord(
                    step=step,
                    change_id=change_id,
                    model=self._model,
                    ok=False,
                    latency_ms=_ms_since(start),
                    input=summary,
                    error=f"{type(exc).__name__}: {exc}"[:500],
                )
            )
            raise  # the caller decides what a failure means (e.g. "accept failed, retry")

        tokens: int = result.total_tokens
        self._log.record(
            CallRecord(
                step=step,
                change_id=change_id,
                model=self._model,
                ok=True,
                latency_ms=_ms_since(start),
                input=summary,
                output={"vectors": len(result.embeddings), "dimensions": self._dimensions},
                input_tokens=tokens,
                cost_usd=tokens * VOYAGE_USD_PER_MILLION_TOKENS / 1_000_000,
            )
        )
        return result.embeddings


def _ms_since(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


def build_embedder() -> VoyageEmbedder:
    """The real embedder, wired from config."""
    settings = get_settings()
    # max_retries: the free tier allows 3 requests a minute, so a retry with backoff beats a failure.
    client = voyageai.Client(api_key=settings.voyage_api_key.get_secret_value(), max_retries=3)
    log = CallLog(settings.database_url.get_secret_value())
    return VoyageEmbedder(client, log, settings.embedding_model, settings.embedding_dimensions)
