"""Initial load: src/knowledge_brain/maintenance/spec.md tests Load-1 to Load-3 (requirement M-1)."""

from pathlib import Path

import psycopg
import pytest
from fake_services import FakeEmbedder
from psycopg.rows import DictRow

from knowledge_brain.maintenance.load_articles import load_articles_if_empty

ARTICLES_PATH = Path(__file__).parents[2] / "data" / "taskflow-kb-articles.json"


def test_load_1_empty_database_gets_30_live_articles_at_version_1(db: psycopg.Connection[DictRow]) -> None:
    loaded = load_articles_if_empty(db, FakeEmbedder(), ARTICLES_PATH)

    assert loaded == 30
    rows = db.execute("SELECT id, version FROM live_articles").fetchall()
    assert len(rows) == 30
    assert all(row["version"] == 1 for row in rows)
    archived = db.execute("SELECT count(*) AS n FROM articles WHERE archived").fetchone()
    assert archived is not None and archived["n"] == 0


def test_load_2_second_startup_does_not_duplicate(db: psycopg.Connection[DictRow]) -> None:
    load_articles_if_empty(db, FakeEmbedder(), ARTICLES_PATH)
    embedder = FakeEmbedder()

    loaded_again = load_articles_if_empty(db, embedder, ARTICLES_PATH)

    assert loaded_again == 0
    assert embedder.calls == []  # no paid call when there is nothing to load
    count = db.execute("SELECT count(*) AS n FROM article_versions").fetchone()
    assert count is not None and count["n"] == 30


def test_load_3_restart_keeps_an_edit(db: psycopg.Connection[DictRow]) -> None:
    load_articles_if_empty(db, FakeEmbedder(), ARTICLES_PATH)
    # A stand-in for a manual edit (the real one is built in stage 4): version 2 goes live.
    db.execute(
        """
        INSERT INTO article_versions (article_id, version, title, category, tags, body, embedding, created_by, source)
        SELECT article_id, 2, title, category, tags, 'Edited body.', embedding, 'reviewer', 'manual'
        FROM article_versions WHERE article_id = 'kb-024' AND version = 1
        """
    )
    db.execute("UPDATE articles SET live_version = 2 WHERE id = 'kb-024'")
    db.commit()

    load_articles_if_empty(db, FakeEmbedder(), ARTICLES_PATH)

    row = db.execute("SELECT version, body FROM live_articles WHERE id = 'kb-024'").fetchone()
    assert row == {"version": 2, "body": "Edited body."}


def test_failed_embedding_loads_nothing(db: psycopg.Connection[DictRow]) -> None:
    with pytest.raises(RuntimeError):
        load_articles_if_empty(db, FakeEmbedder(fail=True), ARTICLES_PATH)

    count = db.execute("SELECT count(*) AS n FROM articles").fetchone()
    assert count is not None and count["n"] == 0
