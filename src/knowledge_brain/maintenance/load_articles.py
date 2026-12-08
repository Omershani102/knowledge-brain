"""The initial load (src/knowledge_brain/maintenance/spec.md T-7, requirement M-1).

On startup, if there are no articles yet, the 30 articles from the JSON file become
version 1 of each article. If there are articles, nothing happens, so edits made
since are never overwritten by the file.
"""

import json
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import DictRow

from knowledge_brain.core.embedder import Embedder


def text_to_embed(title: str, body: str) -> str:
    """The text an article is embedded from. Accept and manual edit must use the same one,
    or a new version would be found by different rules than the version it replaced."""
    return f"{title}\n\n{body}"


def load_articles_if_empty(conn: psycopg.Connection[DictRow], embedder: Embedder, articles_path: Path) -> int:
    """Load the articles if the table is empty. Returns how many were loaded (0 if skipped)."""
    row = conn.execute("SELECT count(*) AS n FROM articles").fetchone()
    if row is not None and row["n"] > 0:
        return 0

    articles: list[dict[str, Any]] = json.loads(articles_path.read_text(encoding="utf-8"))

    # One batched call for all articles, before the transaction: a slow or failed
    # network call should not hold the database open, and if it fails nothing is written.
    vectors = embedder.embed(
        [text_to_embed(a["title"], a["body"]) for a in articles], "document", step="load"
    )

    # All or nothing: 30 articles or none, never a half-loaded store.
    with conn.transaction():
        for article, vector in zip(articles, vectors, strict=True):
            conn.execute(
                "INSERT INTO articles (id, url, live_version) VALUES (%s, %s, 1)",
                (article["id"], article["url"]),
            )
            conn.execute(
                """
                INSERT INTO article_versions
                    (article_id, version, title, category, tags, body, embedding,
                     created_at, created_by, source)
                VALUES (%s, 1, %s, %s, %s, %s, %s, %s, 'seed', 'seed')
                """,
                (
                    article["id"],
                    article["title"],
                    article["category"],
                    article["tags"],
                    article["body"],
                    vector,
                    # The file's updated_at is when this text was last true; keep it as the version's time.
                    article["updated_at"],
                ),
            )
    return len(articles)
