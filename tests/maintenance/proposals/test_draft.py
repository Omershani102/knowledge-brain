"""Drafting and applying edits (T-3 steps 5 and 6, T-4), with a fake model: no cost."""

from datetime import UTC, date, datetime

import pytest

from fake_services import FakeModel
from knowledge_brain.maintenance.changes import ProductChange
from knowledge_brain.maintenance.proposals.candidates import Candidate
from knowledge_brain.maintenance.proposals.decide import ArticleDecision
from knowledge_brain.maintenance.proposals.draft import DraftEdits, Edit, EditError, apply_edits, draft_update

BODY = "Limits per plan:\n\n- **Standard:** 250 actions per month.\n- **Pro:** 1,000 actions per month.\n"
ARTICLE = Candidate("kb-1", 3, "Limits", "Automations", BODY)
CHANGE = ProductChange(
    id="CHG-T1",
    source="channel",
    published_at=datetime(2026, 12, 1, tzinfo=UTC),
    title="Higher limits",
    change_type="update",
    plans_affected=["Standard"],
    description="Standard now gets 500 actions per month.",
)
TODAY = date(2026, 12, 7)
GOOD = DraftEdits(edits=[Edit(find="250 actions per month.", replace="500 actions per month.")], reason="r")


def test_prop_11_applying_edits_changes_only_the_found_text() -> None:
    edits = [
        Edit(find="250 actions per month.", replace="500 actions per month."),
        Edit(find="Limits per plan:", replace="Monthly limits per plan:"),
    ]
    assert apply_edits(BODY, edits) == (
        "Monthly limits per plan:\n\n- **Standard:** 500 actions per month.\n- **Pro:** 1,000 actions per month.\n"
    )


def test_prop_6_a_find_not_in_the_article_is_refused() -> None:
    with pytest.raises(EditError, match="not in the article"):
        apply_edits(BODY, [Edit(find="250 runs per month.", replace="x")])


def test_prop_7_a_find_that_appears_twice_is_refused() -> None:
    with pytest.raises(EditError, match="2 times"):
        apply_edits(BODY, [Edit(find="actions per month.", replace="x")])


def test_overlapping_edits_are_refused() -> None:
    edits = [Edit(find="**Standard:** 250", replace="x"), Edit(find="250 actions per month.", replace="y")]
    with pytest.raises(EditError, match="overlap"):
        apply_edits(BODY, edits)


def test_no_edits_is_refused() -> None:
    with pytest.raises(EditError, match="no edits"):
        apply_edits(BODY, [])


def test_find_is_exact_a_different_line_break_does_not_match() -> None:
    with pytest.raises(EditError):
        apply_edits(BODY, [Edit(find="Limits per plan: - **Standard:**", replace="x")])


def test_draft_without_a_decision_shows_no_earlier_review() -> None:
    model = FakeModel([GOOD])
    assert draft_update(model, CHANGE, ARTICLE, TODAY) == GOOD
    assert "<earlier_review>" not in model.prompts[0]
    assert 'id="kb-1"' in model.prompts[0]


def test_draft_with_a_decision_shows_its_evidence_and_reason() -> None:
    decision = ArticleDecision(
        article_id="kb-1", evidence=["- **Standard:** 250 actions per month."], reason="old limit", action="update"
    )
    model = FakeModel([GOOD])
    draft_update(model, CHANGE, ARTICLE, TODAY, decision)
    assert "<earlier_review>" in model.prompts[0]
    assert "- **Standard:** 250 actions per month." in model.prompts[0]
    assert "old limit" in model.prompts[0]


def test_a_draft_whose_edits_dont_apply_is_refused() -> None:
    bad = DraftEdits(edits=[Edit(find="300 actions", replace="x")], reason="r")
    with pytest.raises(EditError):
        draft_update(FakeModel([bad]), CHANGE, ARTICLE, TODAY)
