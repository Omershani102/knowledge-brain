"""The Voyage embedder logs every call, success or failure, without leaking keys."""

from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from psycopg.rows import DictRow

from knowledge_brain.core.call_log import CallLog
from knowledge_brain.core.embedder import VoyageEmbedder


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
    assert "voyage is down" in row["error"]
