"""Searching for candidate articles: src/knowledge_brain/maintenance/spec.md test Prop-9 (M-25), plus each search method."""

import psycopg
import pytest
from fake_services import DIMENSIONS, FakeEmbedder
from psycopg.rows import DictRow

from knowledge_brain.core.live_articles import SearchMethod, keyword_search, rrf_merge, semantic_search
from knowledge_brain.maintenance.proposals.candidates import find_candidates


def vector_at(index: int) -> list[float]:
    vector = [0.0] * DIMENSIONS
    vector[index] = 1.0
    return vector


def add_article(
    db: psycopg.Connection[DictRow], article_id: str, title: str, body: str, vector: list[float], archived: bool = False
) -> None:
    db.execute("INSERT INTO articles (id, live_version, archived) VALUES (%s, 1, %s)", (article_id, archived))
    db.execute(
        """
        INSERT INTO article_versions (article_id, version, title, category, tags, body, embedding, created_by, source)
        VALUES (%s, 1, %s, 'Views', '{}', %s, %s, 'test', 'seed')
        """,
        (article_id, title, body, vector),
    )
    db.commit()


def test_semantic_search_orders_by_closeness(db: psycopg.Connection[DictRow]) -> None:
    add_article(db, "kb-001", "A", "alpha", vector_at(0))
    add_article(db, "kb-002", "B", "beta", vector_at(1))
    # A query halfway between both, but nearer to kb-002.
    query = [0.0] * DIMENSIONS
    query[0], query[1] = 0.3, 0.9

    assert semantic_search(db, query, k=10) == ["kb-002", "kb-001"]


def test_keyword_search_finds_the_article_with_the_words(db: psycopg.Connection[DictRow]) -> None:
    add_article(db, "kb-019", "Using the Classic Gantt view", "The Classic Gantt view shows tasks on a chart.", vector_at(0))
    add_article(db, "kb-005", "Board views", "Kanban and table views.", vector_at(1))

    assert keyword_search(db, "Classic Gantt view retired", k=10)[0] == "kb-019"


def test_keyword_search_handles_numbers_and_punctuation(db: psycopg.Connection[DictRow]) -> None:
    add_article(db, "kb-024", "Automation limits", "Standard: 250 actions per month.", vector_at(0))

    assert keyword_search(db, "Standard plan: from 250 to 1,000 actions (per month)!", k=10) == ["kb-024"]


def test_rrf_prefers_an_article_high_on_both_lists() -> None:
    # kb-b is 2nd on both lists; kb-a is 1st on one list only.
    merged = rrf_merge([["kb-a", "kb-b", "kb-c"], ["kb-d", "kb-b", "kb-e"]], k=10)

    assert merged[0] == "kb-b"


def test_rrf_returns_at_most_k() -> None:
    assert len(rrf_merge([["a", "b", "c"], ["d", "e", "f"]], k=2)) == 2


@pytest.mark.parametrize("method", ["semantic", "keyword", "hybrid"])
def test_prop_9_archived_article_is_never_a_candidate(db: psycopg.Connection[DictRow], method: SearchMethod) -> None:
    title, description = "Classic Gantt view retired", "The Classic Gantt view will be retired."
    embedder = FakeEmbedder()
    query_vector = embedder.embed([f"{title}\n\n{description}"], "query", step="test")[0]
    # The archived article matches perfectly by words and by meaning.
    add_article(db, "kb-019", title, description, query_vector, archived=True)
    add_article(db, "kb-020", "Timeline view", "Classic Gantt dependencies move to Timeline.", vector_at(5))

    candidates = find_candidates(db, embedder, "CHG-003", title, description, method, k=10)

    ids = [candidate.article_id for candidate in candidates]
    assert "kb-019" not in ids
    assert "kb-020" in ids


def test_candidates_carry_the_live_version_and_full_text(db: psycopg.Connection[DictRow]) -> None:
    add_article(db, "kb-024", "Automation limits", "Standard: 250 actions per month.", vector_at(0))

    [candidate] = find_candidates(db, FakeEmbedder(), "CHG-001", "Automation limits", "250 actions", "keyword", k=5)

    assert (candidate.article_id, candidate.version) == ("kb-024", 1)
    assert candidate.body == "Standard: 250 actions per month."
