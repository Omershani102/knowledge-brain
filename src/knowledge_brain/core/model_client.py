"""Asking Claude a question and getting back a checked Python object.

Every call asks for structured output: the answer must match a pydantic class, so
code reads fields, never free text. Every call is logged in model_calls (input,
output, tokens, cost, latency), success or failure ("see first" rule).

The rest of the code depends on the ModelClient protocol, so tests pass a fake model
that returns a fixed answer or fails on purpose, at no cost.
"""

import time
from typing import Protocol, TypeVar

import anthropic
from pydantic import BaseModel

from knowledge_brain.core.call_log import CallLog, CallRecord
from knowledge_brain.core.config import get_settings

Output = TypeVar("Output", bound=BaseModel)

# USD per million tokens (input, output), for prompts up to 100K tokens. Logged so the
# cost of each step is visible; used to answer "why this model for this task" (D-14).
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
            self._record(step, change_id, start, logged_input, ok=False, error=f"{type(exc).__name__}: {exc}"[:500])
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
                latency_ms=round((time.perf_counter() - start) * 1000),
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
