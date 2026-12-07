"""The model-call log: one row in model_calls for every model or embedding call.

Each row is written on its own short connection, outside the caller's transaction.
That way a failed call is still logged when the caller rolls back its own work
(e.g. a load that fails half-way leaves no articles, but the failed call stays visible).
"""

from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg.types.json import Jsonb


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
