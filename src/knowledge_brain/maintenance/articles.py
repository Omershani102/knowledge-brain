"""What an article is, and the first load of the 30 articles (maintenance/spec.md T-7).

The load runs only when there are no articles, so later edits are never overwritten.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, get_args

import psycopg
from psycopg.rows import DictRow

from knowledge_brain.core.models import Embedder

# The five categories of the 30 articles; the library groups by them and the model must pick one.
Category = Literal["Boards", "Views", "Automations", "Integrations", "Plans & Billing"]


@dataclass(frozen=True)
class Content:
    """An article's content as one version holds it. Also what a person sends from the editor (U-10)."""

    title: str
    category: str
    tags: list[str]
    body: str

    def is_valid(self) -> bool:
        # Checked here too, not only by the endpoint, so no caller stores an article without a known category.
        return bool(self.title.strip()) and bool(self.body.strip()) and self.category in get_args(Category)


def text_to_embed(title: str, body: str) -> str:
    """The text an article is embedded from. Load, accept and manual edit must use the same one,
    or a new version would be found by different rules than the version it replaced."""
    return f"{title}\n\n{body}"


def load_articles_if_empty(conn: psycopg.Connection[DictRow], embedder: Embedder, articles_path: Path) -> int:
    """Load the articles if the table is empty. Returns how many were loaded (0 if skipped)."""
    row = conn.execute("SELECT count(*) AS n FROM articles").fetchone()
    if row is not None and row["n"] > 0:
        return 0

    articles: list[dict[str, Any]] = json.loads(articles_path.read_text(encoding="utf-8"))

    # One batched call, before the transaction, so a failed call writes nothing.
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
