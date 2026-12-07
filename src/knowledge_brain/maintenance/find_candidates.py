"""Finding the articles a change may affect (maintenance/spec.md T-2, M-6, M-25).

Search only narrows the articles to the top K candidates; a model decides on each
later (T-3 step 4). Three methods are built so the retrieval check can measure them
against the answer key and pick one by numbers, not by guess (D-10).

Every query reads through live_articles, so archived articles and old versions are
never candidates (M-25).
"""

from dataclasses import dataclass
from typing import Literal

import psycopg
from psycopg.rows import DictRow

from knowledge_brain.embedder import Embedder

SearchMethod = Literal["semantic", "keyword", "hybrid"]

# The usual constant for Reciprocal Rank Fusion: large enough that one list's top spot
# doesn't outweigh being high on both lists.
RRF_K = 60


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
    """Reciprocal Rank Fusion: merge ranked lists by position, not by score.

    Each article gets 1 / (RRF_K + position) from every list it appears in. Positions are
    comparable across lists even though a cosine distance and a word-match rank are not.
    """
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
