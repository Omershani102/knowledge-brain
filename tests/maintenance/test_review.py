"""Review, manual changes, versions and the read side: tests Rev-1 to Rev-12, Man-1 to Man-4,
Ver-1, Ver-2, Read-1 to Read-3 and Gap-1 from src/knowledge_brain/maintenance/spec.md. No model; a fake embedder."""

import threading
from typing import Any

import psycopg
from fake_services import FakeEmbedder
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from knowledge_brain.maintenance.review import (
    ACCEPT_FAILED,
    ALREADY_DECIDED,
    LOCKED,
    Content,
    OUTDATED,
    accept_proposal,
    archive_article,
    edit_article,
    reject_proposal,
)
from knowledge_brain.core.live_articles import get_article, list_gaps, record_gap, search_articles

OLD = "Standard gets 250 actions per month. Ask about the giraffe plan."
EDITS = [{"find": "250", "replace": "1,000"}, {"find": "giraffe", "replace": "zebrafish"}]
def content(body: str) -> Content:
    """What the editor sends (U-10): all four fields, here with the fixtures' title, category and tags."""
    return Content("Limits", "Automations", ["limits"], body)


NEW_ARTICLE = {"title": "Run history", "category": "Automations", "tags": ["runs", "history", "logs"], "body": "Run history lists runs."}


def add_article(db: psycopg.Connection[DictRow], article_id: str, bodies: list[str]) -> None:
    """An article with one version per body; the last one is live."""
    db.execute("INSERT INTO articles (id, live_version) VALUES (%s, %s)", (article_id, len(bodies)))
    for version, body in enumerate(bodies, start=1):
        vector = FakeEmbedder().embed([body], "document", step="test")[0]
        db.execute(
            "INSERT INTO article_versions (article_id, version, title, category, tags, body, embedding, created_by, source)"
            " VALUES (%s, %s, 'Limits', 'Automations', '{limits}', %s, %s, 'test', 'seed')",
            (article_id, version, body, vector),
        )
    db.commit()


def add_proposal(
    db: psycopg.Connection[DictRow], kind: str, article_id: str | None = "kb-001", base_version: int | None = 3, **extra: Any
) -> int:
    db.execute(
        "INSERT INTO changes (id, source, published_at, title, change_type, plans_affected, description, status)"
        " VALUES ('CHG-T1', 'channel', now(), 't', 'update', '{Standard}', 'd', 'processed') ON CONFLICT DO NOTHING"
    )
    row = db.execute(
        "INSERT INTO proposals (change_id, article_id, kind, base_version, edits, new_article, reason)"
        " VALUES ('CHG-T1', %s, %s, %s, %s, %s, 'r') RETURNING id",
        (
            article_id,
            kind,
            base_version,
            Jsonb(extra.get("edits", EDITS)) if kind == "update" else None,
            Jsonb(NEW_ARTICLE) if kind == "new" else None,
        ),
    ).fetchone()
    db.commit()
    assert row is not None
    return int(row["id"])


def fetch(db: psycopg.Connection[DictRow], sql: str, *params: Any) -> list[dict[str, Any]]:
    db.commit()  # a fresh snapshot, to see what the code under test wrote
    return db.execute(sql, params).fetchall()


def versions(db: psycopg.Connection[DictRow], article_id: str = "kb-001") -> list[dict[str, Any]]:
    return fetch(db, "SELECT version, body, source, created_by, proposal_id FROM article_versions WHERE article_id = %s ORDER BY version", article_id)


def proposal(db: psycopg.Connection[DictRow], proposal_id: int) -> dict[str, Any]:
    return fetch(db, "SELECT * FROM proposals WHERE id = %s", proposal_id)[0]


def article(db: psycopg.Connection[DictRow], article_id: str = "kb-001") -> dict[str, Any]:
    return fetch(db, "SELECT * FROM articles WHERE id = %s", article_id)[0]


def three_versions(db: psycopg.Connection[DictRow]) -> None:
    add_article(db, "kb-001", ["v1 text", "v2 text", OLD])


# ---------------------------------------------------------------------------
# Review


def test_rev_1_accepting_an_update_writes_the_next_version_and_makes_it_live(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)
    pid = add_proposal(db, "update")

    result = accept_proposal(test_db_url, FakeEmbedder(), pid, "omer")

    assert (result.outcome, result.version) == ("accepted", 4)
    assert article(db)["live_version"] == 4
    assert versions(db)[3] == {
        "version": 4, "body": "Standard gets 1,000 actions per month. Ask about the zebrafish plan.",
        "source": "proposal", "created_by": "omer", "proposal_id": pid,
    }
    p = proposal(db, pid)
    assert (p["status"], p["decided_by"]) == ("accepted", "omer") and p["decided_at"] is not None


def test_rev_2_edit_then_accept_stores_the_reviewers_text(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)
    pid = add_proposal(db, "update")

    accept_proposal(test_db_url, FakeEmbedder(), pid, "omer", edited=content("Standard gets 1,500 actions per month."))

    assert versions(db)[3]["body"] == "Standard gets 1,500 actions per month."
    assert proposal(db, pid)["final_article"] == {
        "title": "Limits", "category": "Automations", "tags": ["limits"], "body": "Standard gets 1,500 actions per month.",
    }


def test_rev_3_and_4_reject_with_or_without_a_reason_leaves_the_article(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)
    with_reason, without = add_proposal(db, "update"), add_proposal(db, "archive")

    assert reject_proposal(test_db_url, with_reason, "omer", "wrong numbers").outcome == "rejected"
    assert reject_proposal(test_db_url, without, "omer").outcome == "rejected"

    assert (proposal(db, with_reason)["status"], proposal(db, with_reason)["decision_reason"]) == ("rejected", "wrong numbers")
    assert (proposal(db, without)["status"], proposal(db, without)["decision_reason"]) == ("rejected", None)
    assert article(db)["live_version"] == 3 and not article(db)["archived"] and len(versions(db)) == 3


def test_rev_5_accepting_an_archive_hides_the_article_and_keeps_its_versions(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)
    pid = add_proposal(db, "archive")

    assert accept_proposal(test_db_url, FakeEmbedder(), pid, "omer").outcome == "accepted"

    a = article(db)
    assert (a["archived"], a["archived_by"], a["live_version"]) == (True, "omer", 3)
    assert len(versions(db)) == 3


def test_rev_6_accepting_a_new_article_gives_it_the_next_free_id(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-030", ["the last seed article"])
    pid = add_proposal(db, "new", article_id=None, base_version=None)

    result = accept_proposal(test_db_url, FakeEmbedder(), pid, "omer")

    assert (result.outcome, result.article_id, result.version) == ("accepted", "kb-031", 1)
    assert article(db, "kb-031")["live_version"] == 1
    assert versions(db, "kb-031")[0]["body"] == NEW_ARTICLE["body"]
    assert proposal(db, pid)["article_id"] == "kb-031"  # the proposal points to the article it created


def test_rev_7_after_an_accept_search_finds_the_new_words_not_the_removed_ones(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)
    accept_proposal(test_db_url, FakeEmbedder(), add_proposal(db, "update"), "omer")
    db.commit()

    assert [a.article_id for a in search_articles(db, FakeEmbedder(), "zebrafish", "keyword", 5)] == ["kb-001"]
    assert search_articles(db, FakeEmbedder(), "giraffe", "keyword", 5) == []


def test_rev_8_a_proposal_on_an_older_version_becomes_outdated(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-001", ["v1", "v2", OLD, "v4"])
    pid = add_proposal(db, "update", base_version=3)

    result = accept_proposal(test_db_url, FakeEmbedder(), pid, "omer")

    assert (result.outcome, result.message) == ("outdated", OUTDATED)
    assert proposal(db, pid)["status"] == "outdated"
    assert len(versions(db)) == 4  # no version 5


def test_rev_9_an_update_on_an_article_archived_since_becomes_outdated(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)
    pid = add_proposal(db, "update")
    db.execute("UPDATE articles SET archived = true WHERE id = 'kb-001'")
    db.commit()

    assert accept_proposal(test_db_url, FakeEmbedder(), pid, "omer").outcome == "outdated"
    assert len(versions(db)) == 3


def test_rev_10_two_proposals_on_one_article_accepted_at_once_one_wins(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)
    first = add_proposal(db, "update")
    second = add_proposal(db, "update", edits=[{"find": "250", "replace": "500"}])
    outcomes: list[str] = []

    def accept(pid: int) -> None:
        outcomes.append(accept_proposal(test_db_url, FakeEmbedder(), pid, "omer").outcome)

    threads = [threading.Thread(target=accept, args=(pid,)) for pid in (first, second)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(outcomes) == ["accepted", "outdated"]
    assert len(versions(db)) == 4


def test_rev_11_a_decided_proposal_cant_be_accepted_again(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)
    accepted, rejected = add_proposal(db, "archive"), add_proposal(db, "update")
    accept_proposal(test_db_url, FakeEmbedder(), accepted, "omer")
    reject_proposal(test_db_url, rejected, "omer")

    for pid in (accepted, rejected):
        assert accept_proposal(test_db_url, FakeEmbedder(), pid, "omer").message == ALREADY_DECIDED
    assert reject_proposal(test_db_url, accepted, "omer").outcome == "refused"
    assert (proposal(db, accepted)["status"], proposal(db, rejected)["status"]) == ("accepted", "rejected")
    assert len(versions(db)) == 3


def test_rev_12_an_embedding_failure_writes_nothing_and_says_retry(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)
    pid = add_proposal(db, "update")

    result = accept_proposal(test_db_url, FakeEmbedder(fail=True), pid, "omer")

    assert (result.outcome, result.message) == ("failed", ACCEPT_FAILED)
    assert proposal(db, pid)["status"] == "pending"
    assert len(versions(db)) == 3 and article(db)["live_version"] == 3


# ---------------------------------------------------------------------------
# Manual edit and archive


def test_man_1_a_manual_edit_creates_a_new_live_version(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)

    result = edit_article(test_db_url, FakeEmbedder(), "kb-001", "dana", content("Hand-written text."))

    assert (result.outcome, result.version) == ("saved", 4)
    assert versions(db)[3] == {"version": 4, "body": "Hand-written text.", "source": "manual", "created_by": "dana", "proposal_id": None}
    assert article(db)["live_version"] == 4


def test_man_2_and_3_a_pending_proposal_locks_manual_edit_and_archive(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)
    pid = add_proposal(db, "update")
    embedder = FakeEmbedder()

    edit = edit_article(test_db_url, embedder, "kb-001", "dana", content("Hand-written text."))
    archive = archive_article(test_db_url, "kb-001", "dana")

    for result in (edit, archive):
        assert (result.outcome, result.message, result.blocking_proposal) == ("refused", LOCKED, pid)
    assert embedder.calls == []  # a refused edit costs no embedding
    assert len(versions(db)) == 3 and not article(db)["archived"]


def test_man_4_after_the_proposal_is_decided_the_manual_edit_works(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    three_versions(db)
    reject_proposal(test_db_url, add_proposal(db, "update"), "omer")

    assert edit_article(test_db_url, FakeEmbedder(), "kb-001", "dana", content("Hand-written text.")).outcome == "saved"
    assert archive_article(test_db_url, "kb-001", "dana").outcome == "archived"


# ---------------------------------------------------------------------------
# Versions


def test_ver_1_and_2_versions_are_kept_unchanged_and_numbered_without_gaps(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-001", [OLD])
    before = versions(db)[0]
    edit_article(test_db_url, FakeEmbedder(), "kb-001", "dana", content("Second."))
    pid = add_proposal(db, "update", base_version=2, edits=[{"find": "Second.", "replace": "Third."}])
    accept_proposal(test_db_url, FakeEmbedder(), pid, "omer")

    rows = versions(db)
    assert [r["version"] for r in rows] == [1, 2, 3]
    assert [r["body"] for r in rows] == [OLD, "Second.", "Third."]
    assert rows[0] == before
    assert article(db)["live_version"] == 3


# ---------------------------------------------------------------------------
# The read side and gaps


def test_read_1_only_the_live_version_is_read(db: psycopg.Connection[DictRow]) -> None:
    add_article(db, "kb-001", ["v1 giraffe", "v2 giraffe", "v3 zebrafish"])

    live = get_article(db, "kb-001")

    assert live is not None and (live.version, live.body) == (3, "v3 zebrafish")
    assert search_articles(db, FakeEmbedder(), "giraffe", "keyword", 5) == []


def test_read_2_an_archived_article_is_neither_read_nor_found(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-001", ["zebrafish facts"])
    archive_article(test_db_url, "kb-001", "dana")
    db.commit()

    assert get_article(db, "kb-001") is None
    for method in ("keyword", "semantic", "hybrid"):
        assert search_articles(db, FakeEmbedder(), "zebrafish facts", method, 5) == []


def test_read_3_text_only_in_a_pending_proposal_is_not_found(db: psycopg.Connection[DictRow]) -> None:
    three_versions(db)
    add_proposal(db, "update")  # its edits bring in "zebrafish"

    assert search_articles(db, FakeEmbedder(), "zebrafish", "keyword", 5) == []
    live = get_article(db, "kb-001")
    assert live is not None and "zebrafish" not in live.body


def test_gap_1_a_reported_gap_is_listed_with_its_question_and_time(db: psycopg.Connection[DictRow]) -> None:
    record_gap(db, "Can I export Run history?", "not_covered")

    [gap] = list_gaps(db)

    assert gap.question == "Can I export Run history?" and gap.reason == "not_covered" and gap.asked_at is not None
