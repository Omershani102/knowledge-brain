"""The live-articles contract: what the support agent may read (src/knowledge_brain/maintenance/spec.md M-21, M-23).

The contract between the two sides: every read goes through the live_articles view, so the
agent sees only the live version of articles that are not archived, and never a draft or a
proposal. The support agent calls only these functions.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import psycopg
from psycopg.rows import DictRow

from knowledge_brain.core.embedder import Embedder
from knowledge_brain.core.search import SearchMethod, search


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
    """The top-k live articles for a question, best first. The same search the maintenance side uses (D-20)."""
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
