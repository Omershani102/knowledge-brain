"""The schema itself: safe to apply again, and the read-side view hides archived articles."""

import psycopg
from psycopg.rows import DictRow

from knowledge_brain.core.db import init_db


def test_schema_can_be_applied_twice(test_db_url: str) -> None:
    init_db(test_db_url)  # already applied by the fixture; a second run must not fail


def test_live_view_shows_only_the_live_version_of_unarchived_articles(db: psycopg.Connection[DictRow]) -> None:
    vector = [0.0] * 1024
    db.execute("INSERT INTO articles (id, live_version) VALUES ('kb-001', 2), ('kb-002', 1)")
    db.execute("UPDATE articles SET archived = true WHERE id = 'kb-002'")
    for article_id, version, body in [("kb-001", 1, "old"), ("kb-001", 2, "new"), ("kb-002", 1, "gone")]:
        db.execute(
            "INSERT INTO article_versions (article_id, version, title, category, tags, body, embedding, created_by, source)"
            " VALUES (%s, %s, 't', 'c', '{}', %s, %s, 'test', 'seed')",
            (article_id, version, body, vector),
        )

    rows = db.execute("SELECT id, version, body FROM live_articles").fetchall()

    assert rows == [{"id": "kb-001", "version": 2, "body": "new"}]
