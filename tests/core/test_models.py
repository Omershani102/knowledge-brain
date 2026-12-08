"""Every model call is logged, success or failure, and a failure stores the error type only."""

from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from psycopg.rows import DictRow

from knowledge_brain.core.models import CallLog, ClaudeClient, ModelError, VoyageEmbedder


class StubVoyageClient:
    """Stands in for voyageai.Client: same embed() signature, no network."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def embed(self, texts: list[str], **kwargs: Any) -> SimpleNamespace:
        if self.fail:
            raise ConnectionError("voyage is down")
        return SimpleNamespace(embeddings=[[0.1] * 1024 for _ in texts], total_tokens=1000)


def test_successful_call_is_logged_with_tokens_and_cost(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    embedder = VoyageEmbedder(StubVoyageClient(), CallLog(test_db_url), "voyage-3.5", 1024)

    vectors = embedder.embed(["first text", "second text"], "document", step="load")

    assert len(vectors) == 2
    row = db.execute("SELECT * FROM model_calls").fetchone()
    assert row is not None
    assert row["ok"] is True
    assert row["step"] == "load"
    assert row["input_tokens"] == 1000
    assert float(row["cost_usd"]) == pytest.approx(0.00006)
    assert row["input"]["count"] == 2


def test_failed_call_is_logged_and_raised(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    embedder = VoyageEmbedder(StubVoyageClient(fail=True), CallLog(test_db_url), "voyage-3.5", 1024)

    with pytest.raises(ConnectionError):
        embedder.embed(["text"], "document", step="load")

    row = db.execute("SELECT * FROM model_calls").fetchone()
    assert row is not None
    assert row["ok"] is False
    assert row["error"] == "ConnectionError"  # the type only: SDK messages can carry URLs


class FailingAnthropic:
    """Stands in for anthropic.Anthropic: messages.parse raises, as on a network error."""

    def __init__(self) -> None:
        self.messages = self

    def parse(self, **kwargs: Any) -> None:
        raise RuntimeError("https://api.example.com/v1?key=not-for-the-log")


def test_a_failed_claude_call_is_logged_by_type_only(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    client = ClaudeClient(FailingAnthropic(), CallLog(test_db_url), "claude-haiku-5-5")  # type: ignore[arg-type]

    with pytest.raises(ModelError):
        client.ask(step="decide", system="s", prompt="p", output_type=ModelError)  # type: ignore[arg-type]

    row = db.execute("SELECT ok, error FROM model_calls").fetchone()
    assert row == {"ok": False, "error": "RuntimeError"}
