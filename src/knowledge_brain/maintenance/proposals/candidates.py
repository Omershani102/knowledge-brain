"""Finding the articles a change may affect (src/knowledge_brain/maintenance/spec.md T-2, M-6, M-25).

Search (core/live_articles.py) only narrows the articles to the top K candidates; a model decides
on each later (T-3 step 4).
"""

from dataclasses import dataclass

import psycopg
from psycopg.rows import DictRow

from knowledge_brain.core.live_articles import SearchMethod, search
from knowledge_brain.core.models import Embedder


@dataclass(frozen=True)
class Candidate:
    article_id: str
    version: int  # the live version the model will see; becomes the proposal's base_version
    title: str
    category: str
    body: str


def change_query_text(title: str, description: str) -> str:
    """What we search with: the change's title and description (T-2)."""
    return f"{title}\n\n{description}"


def find_candidates(
    conn: psycopg.Connection[DictRow],
    embedder: Embedder,
    change_id: str,
    title: str,
    description: str,
    method: SearchMethod,
    k: int,
) -> list[Candidate]:
    """The top-k live articles for a change, with the text the model will read."""
    ids = search(conn, embedder, change_query_text(title, description), method, k, change_id)
    if not ids:
        return []
    rows = conn.execute(
        "SELECT id, version, title, category, body FROM live_articles WHERE id = ANY(%s)", (ids,)
    ).fetchall()
    by_id = {row["id"]: row for row in rows}
    return [
        Candidate(row["id"], row["version"], row["title"], row["category"], row["body"])
        for row in (by_id[article_id] for article_id in ids)
    ]
