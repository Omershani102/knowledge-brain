"""The live articles: what the support agent may read, and the search both sides use (maintenance/spec.md M-21, T-2).

Every read goes through the live_articles view, so drafts, proposals, old versions and
archived articles are never seen or found.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import psycopg
from psycopg.rows import DictRow

from knowledge_brain.core.models import Embedder

# ---------------------------------------------------------------------------
# Search: by meaning, by words, or both merged (T-2)

SearchMethod = Literal["semantic", "keyword", "hybrid"]

# The usual constant for Reciprocal Rank Fusion: large enough that one list's top spot
# doesn't outweigh being high on both lists.
RRF_K = 60


def semantic_search(conn: psycopg.Connection[DictRow], query_vector: list[float], k: int) -> list[str]:
    """Article IDs closest in meaning. <=> is pgvector's cosine distance: smaller is closer."""
    rows = conn.execute(
        "SELECT id FROM live_articles ORDER BY embedding <=> %s::vector LIMIT %s",
        (query_vector, k),
    ).fetchall()
    return [row["id"] for row in rows]


def keyword_search(conn: psycopg.Connection[DictRow], query_text: str, k: int) -> list[str]:
    """Article IDs that share the most words with the query, best first.

    The change text is long, so requiring every word would match nothing. Instead each
    word (stemmed by Postgres, e.g. 'limits' -> 'limit') is OR-ed: an article matches if
    it has any of them, and ts_rank orders by how many and how often.
    """
    rows = conn.execute(
        """
        WITH q AS (
            SELECT to_tsquery('english', array_to_string(
                ARRAY(SELECT quote_literal(word) FROM unnest(tsvector_to_array(to_tsvector('english', %s))) AS word),
                ' | '
            )) AS query
        )
        SELECT a.id
        FROM live_articles a, q
        WHERE a.search_text @@ q.query
        ORDER BY ts_rank(a.search_text, q.query) DESC, a.id
        LIMIT %s
        """,
        (query_text, k),
    ).fetchall()
    return [row["id"] for row in rows]


def rrf_merge(rankings: list[list[str]], k: int) -> list[str]:
    """Reciprocal Rank Fusion: merge ranked lists by position, since a cosine distance and a word rank can't be compared."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for position, article_id in enumerate(ranking, start=1):
            scores[article_id] = scores.get(article_id, 0.0) + 1.0 / (RRF_K + position)
    # Ties broken by ID so the order is always the same.
    return sorted(scores, key=lambda article_id: (-scores[article_id], article_id))[:k]


def search(
    conn: psycopg.Connection[DictRow],
    embedder: Embedder,
    query_text: str,
    method: SearchMethod,
    k: int,
    change_id: str | None = None,
) -> list[str]:
    """Top-k article IDs for a query by the chosen method."""
    if method == "keyword":
        return keyword_search(conn, query_text, k)
    vector = embedder.embed([query_text], "query", step="search", change_id=change_id)[0]
    if method == "semantic":
        return semantic_search(conn, vector, k)
    # Hybrid: look deeper in each list than k, so an article ranked 12th by one method
    # and 2nd by the other can still make the merged top k.
    depth = k * 3
    return rrf_merge([semantic_search(conn, vector, depth), keyword_search(conn, query_text, depth)], k)


# ---------------------------------------------------------------------------
# The contract: what the support agent reads and records

@dataclass(frozen=True)
class LiveArticle:
    article_id: str
    version: int
    url: str | None
    title: str
    body: str


GapReason = Literal["not_covered", "not_verified"]


@dataclass(frozen=True)
class Gap:
    question: str
    reason: GapReason
    asked_at: datetime


def get_article(conn: psycopg.Connection[DictRow], article_id: str) -> LiveArticle | None:
    """The live version of one article, or None if it doesn't exist or is archived."""
    row = conn.execute("SELECT id, version, url, title, body FROM live_articles WHERE id = %s", (article_id,)).fetchone()
    return None if row is None else LiveArticle(row["id"], row["version"], row["url"], row["title"], row["body"])


def search_articles(
    conn: psycopg.Connection[DictRow], embedder: Embedder, question: str, method: SearchMethod, k: int
) -> list[LiveArticle]:
    """The top-k live articles for a question, best first."""
    found = [get_article(conn, article_id) for article_id in search(conn, embedder, question, method, k)]
    return [article for article in found if article is not None]


def record_gap(conn: psycopg.Connection[DictRow], question: str, reason: GapReason) -> None:
    """A question the agent declined (M-23), with why, so the team can tell a missing article
    (not_covered) from an agent problem (not_verified)."""
    with conn.transaction():
        conn.execute("INSERT INTO gaps (question, reason) VALUES (%s, %s)", (question, reason))


def list_gaps(conn: psycopg.Connection[DictRow]) -> list[Gap]:
    """For the enablement team, newest first."""
    rows = conn.execute("SELECT question, reason, asked_at FROM gaps ORDER BY asked_at DESC, id DESC").fetchall()
    return [Gap(row["question"], row["reason"], row["asked_at"]) for row in rows]


def count_live(conn: psycopg.Connection[DictRow]) -> int:
    """How many articles the agent can read; the health check reports it."""
    row = conn.execute("SELECT count(*) AS n FROM live_articles").fetchone()
    return row["n"] if row else 0
