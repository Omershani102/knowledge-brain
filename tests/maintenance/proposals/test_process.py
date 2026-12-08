"""Processing a change end to end with a fake model and embedder: tests Prop-1 to Prop-8,
Prop-10, Prop-13, Recv-6, Recv-7, Block-1 to Block-8 and NotRel-1, NotRel-2 from src/knowledge_brain/maintenance/spec.md, plus the new-article format check."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import psycopg
import pytest
from fake_services import FakeEmbedder, FakeModel
from psycopg.rows import DictRow, dict_row

from knowledge_brain.maintenance.changes import ProductChange, claim_change, record_change
from knowledge_brain.maintenance.proposals.decide import ArticleDecision, DecideAnswer
from knowledge_brain.maintenance.proposals.draft import DraftEdits, Edit, NewArticleDraft, format_problems
from knowledge_brain.maintenance.proposals.process import (
    FAILED_SUMMARY,
    claim_for_retry,
    fail_interrupted_changes,
    mark_not_relevant,
    process_change,
    process_received_changes,
)
from knowledge_brain.maintenance.proposals.prompts import NEW_ARTICLE_EXAMPLE
from knowledge_brain.maintenance.screens import blocked_changes, changes_waiting_for

TODAY = date(2026, 12, 7)
LIMITS_BODY = "Plan limits:\n\n- **Standard:** 250 actions per month.\n- **Pro:** 25,000 actions per month."
RECIPES_BODY = "Pick a recipe and set its trigger. Each trigger runs once. Standard: 250 actions per month."
GOOD_BODY = (
    "Run history lists every automation run on a board, so you can see what ran and why something failed.\n\n"
    "**Who can use it**\nRun history is available on the Standard, Pro and Enterprise plans.\n\n"
    "**Open it**\n\n1. Open the board.\n2. Click **Automate > Run history**.\n\n"
    "**What you see**\n\n- Every run, including runs that failed or made no changes\n"
    "- The trigger, each action, the result and the error reason for failed runs\n"
    "- History is kept for 30 days on Standard and 90 days on Pro and Enterprise\n\n"
    "Failed runs can be retried with one click from the same list."
)
NEW = NewArticleDraft(
    title="Automation Run History",
    category="Automations",
    tags=["automations", "history", "runs"],
    body=GOOD_BODY,
    open_questions=["Who can retry a failed run?", "Can history be exported?"],
    reason="r",
)


def add_article(db: psycopg.Connection[DictRow], article_id: str, title: str, body: str) -> None:
    vector = FakeEmbedder().embed([f"{title}\n\n{body}"], "document", step="test")[0]
    db.execute("INSERT INTO articles (id, live_version) VALUES (%s, 1)", (article_id,))
    db.execute(
        """
        INSERT INTO article_versions (article_id, version, title, category, tags, body, embedding, created_by, source)
        VALUES (%s, 1, %s, 'Automations', '{}', %s, %s, 'test', 'seed')
        """,
        (article_id, title, body, vector),
    )
    db.commit()


def add_change(db: psycopg.Connection[DictRow], change_id: str = "CHG-T1", claim: bool = True) -> None:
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
    if claim:
        claim_change(db, change_id)


@pytest.fixture
def setup(db: psycopg.Connection[DictRow]) -> psycopg.Connection[DictRow]:
    add_article(db, "kb-1", "Limits", LIMITS_BODY)
    add_article(db, "kb-2", "Recipes", RECIPES_BODY)
    add_change(db)
    return db


def decision(article_id: str, action: str, evidence: list[str] | None = None) -> ArticleDecision:
    return ArticleDecision(article_id=article_id, evidence=evidence or [], reason=f"{article_id} {action}", action=action)


def answer(*decisions: ArticleDecision, new: bool = False) -> DecideAnswer:
    return DecideAnswer(decisions=list(decisions), needs_new_article=new, new_article_reason="no article explains it")


UPDATE_1 = decision("kb-1", "update", ["- **Standard:** 250 actions per month."])
UPDATE_2 = decision("kb-2", "update", ["Standard: 250 actions per month."])
NONE_2 = decision("kb-2", "none")
EDITS_1 = DraftEdits(
    edits=[Edit(find="- **Standard:** 250 actions per month.", replace="- **Standard:** 1,000 actions per month.")],
    reason="new Standard limit",
)
EDITS_2 = DraftEdits(
    edits=[Edit(find="Standard: 250 actions per month.", replace="Standard: 1,000 actions per month.")], reason="r2"
)


def run(db: psycopg.Connection[DictRow], test_db_url: str, model: FakeModel) -> bool:
    return process_change(test_db_url, FakeEmbedder(), model, "CHG-T1", TODAY)


def retry(test_db_url: str, model: FakeModel) -> bool:
    """What the Retry button does: claim the change back, then process it."""
    return claim_for_retry(test_db_url, "CHG-T1") and process_change(test_db_url, FakeEmbedder(), model, "CHG-T1", TODAY)


def proposals(db: psycopg.Connection[DictRow]) -> list[dict[str, object]]:
    db.commit()  # end this connection's snapshot, so it sees what process_change wrote
    return db.execute("SELECT * FROM proposals ORDER BY id").fetchall()


def change_row(db: psycopg.Connection[DictRow]) -> dict[str, object]:
    db.commit()
    row = db.execute("SELECT status, error_summary FROM changes WHERE id = 'CHG-T1'").fetchone()
    assert row is not None
    return row


def test_prop_1_and_3_an_update_is_saved_and_none_saves_nothing(setup: psycopg.Connection[DictRow], test_db_url: str) -> None:
    assert run(setup, test_db_url, FakeModel([answer(UPDATE_1, NONE_2), EDITS_1]))
    [p] = proposals(setup)
    assert (p["kind"], p["article_id"], p["change_id"], p["base_version"]) == ("update", "kb-1", "CHG-T1", 1)
    assert p["edits"] == [e.model_dump() for e in EDITS_1.edits]
    assert p["reason"] == "new Standard limit" and p["status"] == "pending"
    assert change_row(setup)["status"] == "processed"


def test_prop_2_an_archive_is_saved_with_its_reason_and_no_text(setup: psycopg.Connection[DictRow], test_db_url: str) -> None:
    model = FakeModel([answer(decision("kb-1", "archive", ["Plan limits:"]), NONE_2)])
    assert run(setup, test_db_url, model)
    [p] = proposals(setup)
    assert (p["kind"], p["article_id"], p["reason"], p["edits"], p["new_article"]) == ("archive", "kb-1", "kb-1 archive", None, None)
    assert len(model.prompts) == 1  # no draft call for an archive


def test_prop_4_a_new_article_is_saved_whole(setup: psycopg.Connection[DictRow], test_db_url: str) -> None:
    assert run(setup, test_db_url, FakeModel([answer(decision("kb-1", "none"), NONE_2, new=True), NEW]))
    [p] = proposals(setup)
    assert (p["kind"], p["article_id"], p["base_version"]) == ("new", None, None)
    assert p["new_article"] == {"title": NEW.title, "category": NEW.category, "tags": NEW.tags, "body": NEW.body}


@pytest.mark.parametrize("questions", [["Who can retry a failed run?", "Can history be exported?"], []])
def test_prop_12_a_new_article_is_saved_with_its_open_questions(
    setup: psycopg.Connection[DictRow], test_db_url: str, questions: list[str]
) -> None:
    new = NEW.model_copy(update={"open_questions": questions})
    assert run(setup, test_db_url, FakeModel([answer(decision("kb-1", "none"), NONE_2, new=True), new]))
    [p] = proposals(setup)
    assert p["open_questions"] == questions


def test_prop_5_two_updates_and_a_new_article_are_saved_under_one_change(
    setup: psycopg.Connection[DictRow], test_db_url: str
) -> None:
    assert run(setup, test_db_url, FakeModel([answer(UPDATE_1, UPDATE_2, new=True), EDITS_1, EDITS_2, NEW]))
    saved = proposals(setup)
    assert [(p["kind"], p["article_id"]) for p in saved] == [("update", "kb-1"), ("update", "kb-2"), ("new", None)]
    assert {p["change_id"] for p in saved} == {"CHG-T1"}


@pytest.mark.parametrize(
    "bad_edits",
    [
        pytest.param(DraftEdits(edits=[Edit(find="300 actions", replace="x")], reason="r"), id="Prop-6 find not in the article"),
        pytest.param(DraftEdits(edits=[Edit(find="trigger", replace="x")], reason="r"), id="Prop-7 find appears twice"),
    ],
)
def test_prop_6_7_edits_that_dont_apply_fail_the_change_and_save_nothing(
    setup: psycopg.Connection[DictRow], test_db_url: str, bad_edits: DraftEdits
) -> None:
    # kb-1 drafts fine; kb-2's draft is bad: nothing at all may be saved (M-5).
    assert not run(setup, test_db_url, FakeModel([answer(UPDATE_1, UPDATE_2), EDITS_1, bad_edits]))
    assert proposals(setup) == []
    assert change_row(setup)["status"] == "failed"


def test_prop_8_and_10_a_failed_model_call_fails_the_change_with_a_fixed_message(
    setup: psycopg.Connection[DictRow], test_db_url: str
) -> None:
    assert not run(setup, test_db_url, FakeModel([], fail_on_call=1))
    assert change_row(setup) == {"status": "failed", "error_summary": FAILED_SUMMARY}
    assert proposals(setup) == []


def test_a_new_article_in_the_wrong_format_fails_the_change(setup: psycopg.Connection[DictRow], test_db_url: str) -> None:
    bad = NEW.model_copy(update={"body": "# Run history\n\nToo short."})
    assert not run(setup, test_db_url, FakeModel([answer(decision("kb-1", "none"), NONE_2, new=True), bad]))
    assert change_row(setup)["status"] == "failed"
    assert proposals(setup) == []


def test_recv_6_a_failure_on_the_second_call_then_retry_processes_fully(
    setup: psycopg.Connection[DictRow], test_db_url: str
) -> None:
    assert not run(setup, test_db_url, FakeModel([answer(UPDATE_1, NONE_2)], fail_on_call=2))
    assert change_row(setup)["status"] == "failed" and proposals(setup) == []

    assert retry(test_db_url, FakeModel([answer(UPDATE_1, NONE_2), EDITS_1]))
    assert change_row(setup) == {"status": "processed", "error_summary": None}
    assert len(proposals(setup)) == 1


def test_retry_does_nothing_unless_the_change_failed(setup: psycopg.Connection[DictRow], test_db_url: str) -> None:
    assert not claim_for_retry(test_db_url, "CHG-T1")  # still 'processing'


def test_waiting_changes_are_claimed_and_processed_once(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-1", "Limits", LIMITS_BODY)
    add_change(db, "CHG-T1", claim=False)
    model = FakeModel([answer(UPDATE_1), EDITS_1])
    assert process_received_changes(test_db_url, FakeEmbedder(), model) == ["CHG-T1"]
    # A second pass finds nothing waiting: a change is never processed twice (M-3).
    assert process_received_changes(test_db_url, FakeEmbedder(), FakeModel([])) == []


# --- The new-article format check -----------------------------------------------------


def test_every_existing_article_passes_the_format_check() -> None:
    articles = json.loads(Path("data/taskflow-kb-articles.json").read_text(encoding="utf-8"))
    failing = {a["id"]: p for a in articles if (p := format_problems(a["title"], a["tags"], a["body"], []))}
    assert failing == {}


def test_the_example_in_the_prompt_passes_the_format_check() -> None:
    body = NEW_ARTICLE_EXAMPLE.split("body:\n")[1].split("\nopen_questions:")[0]
    assert format_problems("Use the Workload view", ["workload", "views", "people", "planning"], body, []) == []


@pytest.mark.parametrize(
    ("title", "tags", "body", "problem"),
    [
        ("Run history.", ["a b", "c", "d"], GOOD_BODY, "full stop"),
        ("**Run** history", ["a", "b", "c"], GOOD_BODY, "Markdown"),
        ("Limits", ["a", "b", "c"], GOOD_BODY, "repeats an existing"),
        ("Run history", ["a", "b"], GOOD_BODY, "2 tags"),
        ("Run history", ["Automations", "b", "c"], GOOD_BODY, "lowercase"),
        ("Run history", ["a", "a", "c"], GOOD_BODY, "repeated tags"),
        ("Run history", ["a", "b", "c"], "Too short.", "words"),
        ("Run history", ["a", "b", "c"], "# Run history\n\n" + GOOD_BODY, "# heading"),
        ("Run history", ["a", "b", "c"], GOOD_BODY + "\n\nSee https://x.example.", "link"),
        ("Run history", ["a", "b", "c"], GOOD_BODY + "\n\n<b>Note</b>", "HTML"),
        ("Run history", ["a", "b", "c"], GOOD_BODY + "\n\n**Note: unclosed bold", "bold not closed"),
        ("Run history", ["a", "b", "c"], GOOD_BODY + "\n\n* star item", '"- "'),
        ("Run history", ["a", "b", "c"], GOOD_BODY.replace("2. Click", "3. Click"), "numbered list"),
        ("Run history", ["a", "b", "c"], "- " + GOOD_BODY, "starts with a list"),
    ],
)
def test_format_problems_are_reported(title: str, tags: list[str], body: str, problem: str) -> None:
    assert any(problem in p for p in format_problems(title, tags, body, ["Limits"]))


# ---------------------------------------------------------------------------
# Block-1 to Block-6 (M-26): a change that hits an article already waiting for review.


def add_pending(db: psycopg.Connection[DictRow], article_id: str = "kb-1", change_id: str = "CHG-T0") -> int:
    """A pending proposal on the article from another, earlier change; returns its ID."""
    if db.execute("SELECT 1 FROM changes WHERE id = %s", (change_id,)).fetchone() is None:
        add_change(db, change_id, claim=False)
    row = db.execute(
        "INSERT INTO proposals (change_id, article_id, kind, base_version, reason) "
        "VALUES (%s, %s, 'archive', 1, 'earlier change') RETURNING id",
        (change_id, article_id),
    ).fetchone()
    db.commit()
    assert row is not None
    return int(row["id"])


def blocked_row(db: psycopg.Connection[DictRow]) -> dict[str, object]:
    db.commit()
    row = db.execute("SELECT status, blocked_by, error_summary FROM changes WHERE id = 'CHG-T1'").fetchone()
    assert row is not None
    return row


def own_proposals(db: psycopg.Connection[DictRow]) -> list[dict[str, object]]:
    return [p for p in proposals(db) if p["change_id"] == "CHG-T1"]


def test_block_1_a_pending_proposal_blocks_the_change_before_any_draft(
    setup: psycopg.Connection[DictRow], test_db_url: str
) -> None:
    earlier = add_pending(setup, "kb-1")
    model = FakeModel([answer(UPDATE_1, NONE_2), EDITS_1])

    assert not run(setup, test_db_url, model)

    assert blocked_row(setup) == {"status": "blocked", "blocked_by": [earlier], "error_summary": None}
    assert own_proposals(setup) == []
    assert len(model.prompts) == 1  # the decide call only; no draft


def test_block_2_one_blocked_article_blocks_the_whole_change(setup: psycopg.Connection[DictRow], test_db_url: str) -> None:
    earlier = add_pending(setup, "kb-2")

    assert not run(setup, test_db_url, FakeModel([answer(UPDATE_1, UPDATE_2), EDITS_1, EDITS_2]))

    assert blocked_row(setup)["blocked_by"] == [earlier]
    assert own_proposals(setup) == []  # nothing for kb-1 either (M-5)


def test_block_3_none_and_a_new_article_do_not_block(setup: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_pending(setup, "kb-2")

    assert run(setup, test_db_url, FakeModel([answer(UPDATE_1, NONE_2, new=True), EDITS_1, NEW]))

    assert blocked_row(setup)["status"] == "processed"
    assert [p["kind"] for p in own_proposals(setup)] == ["update", "new"]


class ProposalAppearsWhileDrafting(FakeModel):
    """On the draft call, another change saves a pending proposal on kb-1 (a race)."""

    def __init__(self, answers: list[object], db_url: str) -> None:
        super().__init__(answers)
        self.db_url = db_url
        self.inserted: int | None = None

    def ask(self, *, step: str, system: str, prompt: str, output_type: type, change_id: str | None = None) -> object:
        if step == "draft" and self.inserted is None:
            with psycopg.connect(self.db_url, row_factory=dict_row) as other:
                self.inserted = add_pending(other, "kb-1")
        return super().ask(step=step, system=system, prompt=prompt, output_type=output_type, change_id=change_id)


def test_block_4_a_proposal_that_appears_during_drafting_blocks_the_save(
    setup: psycopg.Connection[DictRow], test_db_url: str
) -> None:
    model = ProposalAppearsWhileDrafting([answer(UPDATE_1, NONE_2), EDITS_1], test_db_url)

    assert not run(setup, test_db_url, model)

    assert blocked_row(setup)["blocked_by"] == [model.inserted]
    assert own_proposals(setup) == []


def test_block_5_retry_is_refused_while_the_blocking_proposal_waits(
    setup: psycopg.Connection[DictRow], test_db_url: str
) -> None:
    earlier = add_pending(setup, "kb-1")
    assert not run(setup, test_db_url, FakeModel([answer(UPDATE_1, NONE_2)]))

    assert not claim_for_retry(test_db_url, "CHG-T1")  # so no model call either

    assert blocked_row(setup) == {"status": "blocked", "blocked_by": [earlier], "error_summary": None}


def test_block_6_after_the_blocking_proposal_is_accepted_retry_drafts_on_the_new_version(
    setup: psycopg.Connection[DictRow], test_db_url: str
) -> None:
    earlier = add_pending(setup, "kb-1")
    assert not run(setup, test_db_url, FakeModel([answer(UPDATE_1, NONE_2)]))

    # An accept's result, written directly: version 2 is live.
    add_version_2(setup)
    setup.execute("UPDATE proposals SET status = 'accepted' WHERE id = %s", (earlier,))
    setup.commit()

    assert retry(test_db_url, FakeModel([answer(UPDATE_1, NONE_2), EDITS_1]))

    assert blocked_row(setup) == {"status": "processed", "blocked_by": None, "error_summary": None}
    [p] = own_proposals(setup)
    assert p["base_version"] == 2


def test_recv_7_a_change_left_processing_by_a_stopped_app_is_failed_and_can_be_retried(
    setup: psycopg.Connection[DictRow], test_db_url: str
) -> None:
    # The fixture claimed CHG-T1 ('processing') and nothing processes it: the app stopped.
    assert fail_interrupted_changes(test_db_url) == 1
    assert change_row(setup) == {"status": "failed", "error_summary": FAILED_SUMMARY}

    assert retry(test_db_url, FakeModel([answer(UPDATE_1, NONE_2), EDITS_1]))
    assert change_row(setup)["status"] == "processed"


class ArticleChangesWhileDrafting(FakeModel):
    """On the draft call, kb-1 gets a manual edit (version 2) or is archived."""

    def __init__(self, answers: list[object], db_url: str, archive: bool) -> None:
        super().__init__(answers)
        self.db_url = db_url
        self.archive = archive
        self.done = False

    def ask(self, *, step: str, system: str, prompt: str, output_type: type, change_id: str | None = None) -> object:
        if step == "draft" and not self.done:
            self.done = True
            with psycopg.connect(self.db_url, row_factory=dict_row) as other:
                if self.archive:
                    other.execute("UPDATE articles SET archived = true WHERE id = 'kb-1'")
                else:
                    add_version_2(other)
        return super().ask(step=step, system=system, prompt=prompt, output_type=output_type, change_id=change_id)


def add_version_2(db: psycopg.Connection[DictRow]) -> None:
    """A new live version of kb-1, as an accept or a manual edit writes it."""
    vector = FakeEmbedder().embed(["v2"], "document", step="test")[0]
    db.execute(
        "INSERT INTO article_versions (article_id, version, title, category, tags, body, embedding, created_by, source)"
        " VALUES ('kb-1', 2, 'Limits', 'Automations', '{}', %s, %s, 'test', 'manual')",
        (LIMITS_BODY.replace("25,000", "50,000"), vector),
    )
    db.execute("UPDATE articles SET live_version = 2 WHERE id = 'kb-1'")
    db.commit()


@pytest.mark.parametrize("archive", [False, True], ids=["manual edit", "archive"])
def test_prop_13_an_article_that_changes_while_drafting_fails_the_change(
    setup: psycopg.Connection[DictRow], test_db_url: str, archive: bool
) -> None:
    assert not run(setup, test_db_url, ArticleChangesWhileDrafting([answer(UPDATE_1, NONE_2), EDITS_1], test_db_url, archive))

    assert change_row(setup) == {"status": "failed", "error_summary": FAILED_SUMMARY}
    assert proposals(setup) == []
    if not archive:
        # Retry drafts on the new text, so the proposal is based on version 2.
        assert retry(test_db_url, FakeModel([answer(UPDATE_1, NONE_2), EDITS_1]))
        [p] = proposals(setup)
        assert p["base_version"] == 2


# ---------------------------------------------------------------------------
# Block-7, Block-8 (M-28) and NotRel-1, NotRel-2 (M-29): showing blocked changes, closing one.


def test_block_7_blocked_changes_lists_the_blockers_and_becomes_ready(
    setup: psycopg.Connection[DictRow], test_db_url: str
) -> None:
    earlier = add_pending(setup, "kb-1")
    run(setup, test_db_url, FakeModel([answer(UPDATE_1, NONE_2)]))

    [blocked] = blocked_changes(setup)
    assert (blocked.change_id, blocked.ready) == ("CHG-T1", False)
    assert [(b.proposal_id, b.article_id, b.change_id) for b in blocked.blockers] == [(earlier, "kb-1", "CHG-T0")]

    setup.execute("UPDATE proposals SET status = 'rejected' WHERE id = %s", (earlier,))
    setup.commit()
    assert blocked_changes(setup)[0].ready


def test_block_8_changes_waiting_for_a_proposal(setup: psycopg.Connection[DictRow], test_db_url: str) -> None:
    earlier = add_pending(setup, "kb-1")
    other = add_pending(setup, "kb-2")
    run(setup, test_db_url, FakeModel([answer(UPDATE_1, NONE_2)]))
    setup.commit()

    assert changes_waiting_for(setup, earlier) == ["CHG-T1"]
    assert changes_waiting_for(setup, other) == []


def test_notrel_1_a_blocked_change_marked_not_relevant_is_closed_without_the_model(
    setup: psycopg.Connection[DictRow], test_db_url: str
) -> None:
    add_pending(setup, "kb-1")
    run(setup, test_db_url, FakeModel([answer(UPDATE_1, NONE_2)]))

    assert mark_not_relevant(test_db_url, "CHG-T1", "omer", "CHG-001 was edited to 1,500 already")

    setup.commit()
    row = setup.execute("SELECT status, closed_by, closed_at, closed_reason, blocked_by FROM changes WHERE id = 'CHG-T1'").fetchone()
    assert row is not None
    assert (row["status"], row["closed_by"], row["closed_reason"], row["blocked_by"]) == (
        "not_relevant", "omer", "CHG-001 was edited to 1,500 already", None,
    )
    assert row["closed_at"] is not None
    assert blocked_changes(setup) == []
    assert not claim_for_retry(test_db_url, "CHG-T1")
    assert own_proposals(setup) == []


def test_notrel_2_a_processed_change_cant_be_marked_not_relevant(
    setup: psycopg.Connection[DictRow], test_db_url: str
) -> None:
    assert run(setup, test_db_url, FakeModel([answer(UPDATE_1, NONE_2), EDITS_1]))

    assert not mark_not_relevant(test_db_url, "CHG-T1", "omer")
    assert change_row(setup)["status"] == "processed"
