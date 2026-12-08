"""Calling the models: Claude for structured answers, Voyage for embeddings, and a log row for every call.

A Claude answer must match a pydantic class, so code reads fields, never free text. The rest of
the code depends on the ModelClient and Embedder protocols, so tests pass fakes at no cost.
"""

import time
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypeVar

import anthropic
import psycopg
import voyageai
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from knowledge_brain.core.config import get_settings

# ---------------------------------------------------------------------------
# The call log. Each row has its own connection, so a failed call stays logged
# even when the caller rolls back its own work.


def ms_since(start: float) -> int:
    """Milliseconds since a time.perf_counter() reading: the latency of one call."""
    return round((time.perf_counter() - start) * 1000)


@dataclass(frozen=True)
class CallRecord:
    step: str  # 'load', 'decide', 'draft', 'accept', ...
    model: str
    ok: bool
    latency_ms: int
    change_id: str | None = None
    input: dict[str, Any] | None = None  # a summary of what was sent; never keys
    output: dict[str, Any] | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    error: str | None = None


class CallLog:
    def __init__(self, database_url: str) -> None:
        self._database_url = database_url

    def record(self, call: CallRecord) -> None:
        with psycopg.connect(self._database_url, autocommit=True) as conn:
            conn.execute(
                """
                INSERT INTO model_calls
                    (step, change_id, model, input, output, input_tokens, output_tokens,
                     cost_usd, latency_ms, ok, error)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    call.step,
                    call.change_id,
                    call.model,
                    Jsonb(call.input) if call.input is not None else None,
                    Jsonb(call.output) if call.output is not None else None,
                    call.input_tokens,
                    call.output_tokens,
                    call.cost_usd,
                    call.latency_ms,
                    call.ok,
                    call.error,
                ),
            )


# ---------------------------------------------------------------------------
# Claude

Output = TypeVar("Output", bound=BaseModel)

# USD per million tokens (input, output), logged per call so models can be compared by cost.
PRICES_PER_MILLION: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}


class ModelError(Exception):
    """The model call failed or its answer didn't fit the expected shape."""


class ModelClient(Protocol):
    def ask(
        self, *, step: str, system: str, prompt: str, output_type: type[Output], change_id: str | None = None
    ) -> Output: ...


class ClaudeClient:
    def __init__(self, client: anthropic.Anthropic, log: CallLog, model: str, max_tokens: int = 8000) -> None:
        self._client = client
        self._log = log
        self._model = model
        self._max_tokens = max_tokens

    def ask(
        self, *, step: str, system: str, prompt: str, output_type: type[Output], change_id: str | None = None
    ) -> Output:
        start = time.perf_counter()
        logged_input = {"system": system, "prompt": prompt, "output_type": output_type.__name__}
        try:
            response = self._client.messages.parse(
                model=self._model,
                max_tokens=self._max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_format=output_type,
            )
        except Exception as exc:
            # Type only: SDK messages can carry URLs or request details; nothing secret is stored.
            self._record(step, change_id, start, logged_input, ok=False, error=type(exc).__name__)
            raise ModelError(type(exc).__name__) from exc

        usage = response.usage
        parsed = response.parsed_output
        if parsed is None:
            # e.g. stop_reason 'max_tokens' or 'refusal': no answer of the expected shape.
            error = f"no structured output (stop_reason={response.stop_reason})"
            self._record(step, change_id, start, logged_input, ok=False, error=error, usage=usage)
            raise ModelError(error)

        self._record(step, change_id, start, logged_input, ok=True, output=parsed.model_dump(), usage=usage)
        return parsed

    def _record(
        self,
        step: str,
        change_id: str | None,
        start: float,
        logged_input: dict[str, str],
        *,
        ok: bool,
        output: dict[str, object] | None = None,
        error: str | None = None,
        usage: anthropic.types.Usage | None = None,
    ) -> None:
        input_tokens = usage.input_tokens if usage else None
        output_tokens = usage.output_tokens if usage else None
        cost = None
        if usage and self._model in PRICES_PER_MILLION:
            price_in, price_out = PRICES_PER_MILLION[self._model]
            cost = (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1_000_000
        self._log.record(
            CallRecord(
                step=step,
                change_id=change_id,
                model=self._model,
                ok=ok,
                latency_ms=ms_since(start),
                input=logged_input,
                output=output,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost,
                error=error,
            )
        )


def build_model_client(model: str | None = None) -> ClaudeClient:
    """The real client, wired from config. `model` overrides the configured one (for comparisons)."""
    settings = get_settings()
    # max_retries: the SDK waits and retries on rate limits and server errors.
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key.get_secret_value(), max_retries=3)
    return ClaudeClient(client, CallLog(settings.database_url.get_secret_value()), model or settings.claude_model)


# ---------------------------------------------------------------------------
# Voyage

# Voyage embeds a stored text as a 'document' and a search text as a 'query',
# so a question lands close to the passage that answers it, not to similar questions.
InputType = Literal["document", "query"]

# voyage-3.5 list price per million tokens; logged even inside the free tier.
VOYAGE_USD_PER_MILLION_TOKENS = 0.06


class Embedder(Protocol):
    def embed(
        self, texts: list[str], input_type: InputType, *, step: str, change_id: str | None = None
    ) -> list[list[float]]: ...


class VoyageEmbedder:
    def __init__(self, client: Any, log: CallLog, model: str, dimensions: int) -> None:
        self._client = client
        self._log = log
        self._model = model
        self._dimensions = dimensions

    def embed(
        self, texts: list[str], input_type: InputType, *, step: str, change_id: str | None = None
    ) -> list[list[float]]:
        # A summary, not the full texts.
        summary = {"count": len(texts), "input_type": input_type, "first": texts[0][:80] if texts else ""}
        start = time.perf_counter()
        try:
            result = self._client.embed(
                texts, model=self._model, input_type=input_type, output_dimension=self._dimensions
            )
        except Exception as exc:
            # Type only: SDK messages can carry URLs or request details; nothing secret is stored.
            self._log.record(
                CallRecord(
                    step=step,
                    change_id=change_id,
                    model=self._model,
                    ok=False,
                    latency_ms=ms_since(start),
                    input=summary,
                    error=type(exc).__name__,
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
                latency_ms=ms_since(start),
                input=summary,
                output={"vectors": len(result.embeddings), "dimensions": self._dimensions},
                input_tokens=tokens,
                cost_usd=tokens * VOYAGE_USD_PER_MILLION_TOKENS / 1_000_000,
            )
        )
        return result.embeddings


def build_embedder() -> VoyageEmbedder:
    """The real embedder, wired from config."""
    settings = get_settings()
    # max_retries: the free tier allows 3 requests a minute, so a retry with backoff beats a failure.
    client = voyageai.Client(api_key=settings.voyage_api_key.get_secret_value(), max_retries=3)
    log = CallLog(settings.database_url.get_secret_value())
    return VoyageEmbedder(client, log, settings.embedding_model, settings.embedding_dimensions)
