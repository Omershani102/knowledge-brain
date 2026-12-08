"""Lessons from the reviewer's feedback: tests Les-1 to Les-5, Les-7 to Les-14 and Les-17 from
src/knowledge_brain/maintenance/learning/spec.md. A fake model and embedder, the real test database.
The endpoint tests (Les-6, Les-15, Les-16) are in tests/app/test_lessons_api.py; Les-18 in test_boundaries.py."""

import threading
from datetime import UTC, date, datetime
from typing import Any

import psycopg
import pytest
from fake_services import FakeEmbedder, FakeModel
from psycopg.rows import DictRow

from knowledge_brain.core.db import connect
from knowledge_brain.maintenance.decide import ArticleDecision, DecideAnswer
from knowledge_brain.maintenance.draft import DraftEdits, Edit, NewArticleDraft
from knowledge_brain.maintenance.learning.lessons import (
    LESSON_FAILED,
    active_lessons,
    delete_lesson,
    learn,
    lessons_document,
    save_lesson,
)
from knowledge_brain.maintenance.learning.write_lesson import LessonError, WriteLessonAnswer, check_answer
from knowledge_brain.maintenance.process_change import process_change
from knowledge_brain.maintenance.prompts import (
    build_decide_system_prompt,
    build_draft_system_prompt,
    build_new_article_system_prompt,
)
from knowledge_brain.maintenance.receive_changes import ProductChange, claim_change, record_change
from knowledge_brain.maintenance.review import reject_proposal

TODAY = date(2026, 12, 7)
LIMITS_BODY = "Plan limits:\n\n- **Standard:** 250 actions per month.\n- **Pro:** 25,000 actions per month."
REASON = "Should update the number, not archive."
LESSON = "When a plan limit changes, update the number in the article. Don't propose archiving it."


def add_article(db: psycopg.Connection[DictRow]) -> None:
    vector = FakeEmbedder().embed(["Limits"], "document", step="test")[0]
    db.execute("INSERT INTO articles (id, live_version) VALUES ('kb-1', 1)")
    db.execute(
        "INSERT INTO article_versions (article_id, version, title, category, tags, body, embedding, created_by, source)"
        " VALUES ('kb-1', 1, 'Limits', 'Automations', '{}', %s, %s, 'test', 'seed')",
        (LIMITS_BODY, vector),
    )
    db.commit()


def add_change(db: psycopg.Connection[DictRow], change_id: str) -> None:
    change = ProductChange(
        id=change_id,
        source="channel",
        published_at=datetime(2026, 12, 1, tzinfo=UTC),
        title="Higher limits",
        change_type="update",
        plans_affected=["Standard"],
        description="Standard now gets 1,000 actions per month.",
    )
    record_change(db, change)
    claim_change(db, change_id)


def add_proposal(db: psycopg.Connection[DictRow], change_id: str = "CHG-T1") -> int:
    row = db.execute(
        "INSERT INTO proposals (change_id, article_id, kind, base_version, reason)"
        " VALUES (%s, 'kb-1', 'archive', 1, 'The limit changed.') RETURNING id",
        (change_id,),
    ).fetchone()
    db.commit()
    assert row is not None
    return int(row["id"])


def add_lesson(db: psycopg.Connection[DictRow], text: str, proposal_id: int, **marks: Any) -> int:
    row = db.execute(
        "INSERT INTO lessons (text, source, source_text, proposal_id, created_by) VALUES (%s, 'reject', %s, %s, 'dana') RETURNING id",
        (text, text, proposal_id),
    ).fetchone()
    assert row is not None
    if marks.get("replaced_by"):
        db.execute("UPDATE lessons SET replaced_by = %s WHERE id = %s", (marks["replaced_by"], row["id"]))
    if marks.get("deleted"):
        db.execute("UPDATE lessons SET deleted_by = 'dana', deleted_at = now() WHERE id = %s", (row["id"],))
    db.commit()
    return int(row["id"])


@pytest.fixture
def proposal_id(db: psycopg.Connection[DictRow]) -> int:
    add_article(db)
    add_change(db, "CHG-T1")
    return add_proposal(db)


def answer(action: str, text: str = "", replaces: list[int] | None = None) -> WriteLessonAnswer:
    return WriteLessonAnswer(reason="r", action=action, text=text, replaces=replaces or [])  # type: ignore[arg-type]


def lessons(db: psycopg.Connection[DictRow]) -> list[dict[str, Any]]:
    db.commit()  # a fresh snapshot, to see what the code under test wrote
    return db.execute("SELECT * FROM lessons ORDER BY id").fetchall()


# ---------------------------------------------------------------------------
# Learning a lesson


def test_les_1_a_reject_reason_becomes_a_lesson(db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int) -> None:
    reject_proposal(test_db_url, proposal_id, "dana", REASON)
    model = FakeModel([answer("add", LESSON)])

    result = learn(test_db_url, model, proposal_id, "dana", "reject", REASON)

    assert result.outcome == "added" and result.text == LESSON
    [row] = lessons(db)
    assert (row["id"], row["text"], row["source"], row["source_text"], row["proposal_id"], row["created_by"]) == (
        result.lesson_id, LESSON, "reject", REASON, proposal_id, "dana",
    )
    assert model.steps == ["write_lesson"] and REASON in model.prompts[0]


def test_les_3_a_one_off_writes_nothing(db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int) -> None:
    result = learn(test_db_url, FakeModel([answer("skip")]), proposal_id, "dana", "reject", "Wrong number, it's 500.")
    assert result.outcome == "skipped" and lessons(db) == []


def test_les_4_a_known_lesson_writes_nothing(db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int) -> None:
    add_lesson(db, LESSON, proposal_id)
    result = learn(test_db_url, FakeModel([answer("none")]), proposal_id, "dana", "reject", REASON)
    assert result.outcome == "known" and len(lessons(db)) == 1


def test_les_5_the_newest_replaces_and_the_old_one_is_kept(db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int) -> None:
    first = add_lesson(db, "When a plan limit changes, archive the article.", proposal_id)
    second = add_lesson(db, "Keep menu paths in bold.", proposal_id)

    result = learn(test_db_url, FakeModel([answer("replace", LESSON, [first])]), proposal_id, "dana", "reject", REASON)

    assert result.outcome == "replaced" and result.replaced == [first]
    rows = {row["id"]: row for row in lessons(db)}
    assert rows[first]["replaced_by"] == result.lesson_id
    assert rows[second]["replaced_by"] is None
    with connect(test_db_url) as conn:
        assert active_lessons(conn) == [(second, "Keep menu paths in bold."), (result.lesson_id, LESSON)]


def test_les_7_a_lesson_written_on_edit_is_never_a_one_off(db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int) -> None:
    result = learn(test_db_url, FakeModel([answer("skip")]), proposal_id, "dana", "edit", LESSON)
    assert (result.outcome, result.message) == ("failed", LESSON_FAILED)
    assert lessons(db) == []


# ---------------------------------------------------------------------------
# Checks on the model's answer


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(answer("add", ""), id="add with empty text"),
        pytest.param(answer("add", "x" * 301), id="add with 301 characters"),
        pytest.param(answer("replace", LESSON), id="replace with no ids"),
        pytest.param(answer("replace", LESSON, [99]), id="replace an unknown lesson"),
        pytest.param(answer("add", LESSON, [1]), id="add with ids"),
    ],
)
def test_les_8_answers_that_break_a_rule_are_refused(bad: WriteLessonAnswer) -> None:
    with pytest.raises(LessonError):
        check_answer(bad, {1}, "reject")


def test_les_8_a_refused_answer_writes_nothing(db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int) -> None:
    replaced = add_lesson(db, "old", proposal_id)
    add_lesson(db, "new", proposal_id)
    db.execute("UPDATE lessons SET replaced_by = 2 WHERE id = %s", (replaced,))
    db.commit()

    result = learn(test_db_url, FakeModel([answer("replace", LESSON, [replaced])]), proposal_id, "dana", "reject", REASON)

    assert result.outcome == "failed" and len(lessons(db)) == 2


def test_les_8_300_characters_are_allowed() -> None:
    check_answer(answer("add", "x" * 300), set(), "reject")


def test_les_9_the_model_sees_only_active_lessons(db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int) -> None:
    add_lesson(db, "ACTIVE lesson", proposal_id)
    add_lesson(db, "REPLACED lesson", proposal_id, replaced_by=1)
    add_lesson(db, "DELETED lesson", proposal_id, deleted=True)
    model = FakeModel([answer("skip")])

    learn(test_db_url, model, proposal_id, "dana", "reject", REASON)

    assert "ACTIVE lesson" in model.prompts[0]
    assert "REPLACED lesson" not in model.prompts[0] and "DELETED lesson" not in model.prompts[0]


# ---------------------------------------------------------------------------
# Failures never block the decision (M-44)


def test_les_10_a_failed_model_call_keeps_the_reject(db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int) -> None:
    reject_proposal(test_db_url, proposal_id, "dana", REASON)

    result = learn(test_db_url, FakeModel([], fail_on_call=1), proposal_id, "dana", "reject", REASON)

    assert (result.outcome, result.message) == ("failed", LESSON_FAILED)
    assert lessons(db) == []
    row = db.execute("SELECT status, decision_reason FROM proposals WHERE id = %s", (proposal_id,)).fetchone()
    assert row == {"status": "rejected", "decision_reason": REASON}


def test_les_11_two_replaces_of_the_same_lesson_at_once(db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int) -> None:
    old = add_lesson(db, "old", proposal_id)
    errors: list[Exception] = []
    started = threading.Barrier(2)

    def replace(text: str) -> None:
        started.wait()
        try:
            with connect(test_db_url) as conn, conn.transaction():
                save_lesson(conn, answer("replace", text, [old]), "reject", text, proposal_id, "dana")
        except LessonError as exc:
            errors.append(exc)

    threads = [threading.Thread(target=replace, args=(text,)) for text in ("first", "second")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(errors) == 1
    rows = lessons(db)
    assert len(rows) == 2  # the old one and exactly one new one
    with connect(test_db_url) as conn:
        assert len(active_lessons(conn)) == 1


# ---------------------------------------------------------------------------
# The lessons in the prompts (M-41)


def test_les_13_the_lessons_block_says_how_to_use_them() -> None:
    section = lessons_document([(1, "older"), (2, "newer")])
    assert section.index("- newer") < section.index("- older")
    assert "never adds facts" in section and "follow the one listed first" in section


def test_les_12_no_lessons_leaves_the_prompts_as_they_were() -> None:
    for build in (build_decide_system_prompt, build_draft_system_prompt, build_new_article_system_prompt):
        assert build("") == build()
        assert "reviewer_lessons" not in build()


GOOD_BODY = (
    "Run history lists every automation run on a board, so you can see what ran and why something failed.\n\n"
    "**Who can use it**\nRun history is available on the Standard, Pro and Enterprise plans.\n\n"
    "**Open it**\n\n1. Open the board.\n2. Click **Automate > Run history**.\n\n"
    "**What you see**\n\n- Every run, including runs that failed or made no changes\n"
    "- The trigger, each action, the result and the error reason for failed runs\n"
    "- History is kept for 30 days on Standard and 90 days on Pro and Enterprise\n\n"
    "Failed runs can be retried with one click from the same list."
)
UPDATE = ArticleDecision(article_id="kb-1", evidence=["- **Standard:** 250 actions per month."], reason="r", action="update")
DECIDE = DecideAnswer(decisions=[UPDATE], needs_new_article=True, new_article_reason="no article explains it")
EDITS = DraftEdits(edits=[Edit(find="- **Standard:** 250 actions per month.", replace="- **Standard:** 1,000 actions per month.")], reason="r")
NEW = NewArticleDraft(title="Automation Run History", category="Automations", tags=["automations", "history", "runs"], body=GOOD_BODY, open_questions=[], reason="r")


def test_les_13_every_call_of_a_change_gets_the_active_lessons(db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int) -> None:
    add_lesson(db, "FIRST active", proposal_id)
    add_lesson(db, "REPLACED one", proposal_id, replaced_by=1)
    add_lesson(db, "DELETED one", proposal_id, deleted=True)
    add_lesson(db, "SECOND active", proposal_id)
    # The lessons came from a rejected proposal; a pending one would block the update of kb-1 (M-26).
    db.execute("UPDATE proposals SET status = 'rejected' WHERE id = %s", (proposal_id,))
    db.commit()
    add_change(db, "CHG-T2")
    model = FakeModel([DECIDE, EDITS, NEW])

    assert process_change(test_db_url, FakeEmbedder(), model, "CHG-T2", TODAY)

    assert model.steps == ["decide", "draft", "draft_new_article"]
    for system in model.systems:
        section = system[system.index("<reviewer_lessons>"):]
        assert system.endswith("</reviewer_lessons>")
        assert section.index("SECOND active") < section.index("FIRST active")  # newest first (LT-5)
        assert "REPLACED one" not in section and "DELETED one" not in section


def test_les_14_a_lesson_reaches_only_the_changes_processed_after_it(
    db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int
) -> None:
    add_change(db, "CHG-T2")
    before = FakeModel([DecideAnswer(decisions=[UPDATE.model_copy(update={"action": "none", "evidence": []})], needs_new_article=False, new_article_reason="")])
    process_change(test_db_url, FakeEmbedder(), before, "CHG-T2", TODAY)

    add_lesson(db, LESSON, proposal_id)
    add_change(db, "CHG-T3")
    after = FakeModel([DecideAnswer(decisions=[UPDATE.model_copy(update={"action": "none", "evidence": []})], needs_new_article=False, new_article_reason="")])
    process_change(test_db_url, FakeEmbedder(), after, "CHG-T3", TODAY)

    assert LESSON not in before.systems[0]
    assert LESSON in after.systems[0]


# ---------------------------------------------------------------------------
# Delete (M-43)


def test_les_17_deleting_a_replacing_lesson_doesnt_bring_back_the_old_one(
    db: psycopg.Connection[DictRow], test_db_url: str, proposal_id: int
) -> None:
    old = add_lesson(db, "old", proposal_id)
    new = add_lesson(db, "new", proposal_id)
    db.execute("UPDATE lessons SET replaced_by = %s WHERE id = %s", (new, old))
    db.commit()

    assert delete_lesson(test_db_url, new, "dana")

    with connect(test_db_url) as conn:
        assert active_lessons(conn) == []
    assert not delete_lesson(test_db_url, new, "dana")  # already deleted
