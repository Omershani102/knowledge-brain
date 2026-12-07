"""The decide step's code (T-3 step 4), with a fake model: no cost, same result every run.

These test the checks around the model, not the model's judgement; the judgement is
measured by evals/decision_check.py against the answer key.
"""

import re
from datetime import UTC, date, datetime

import pytest

from knowledge_brain.maintenance.decide import ArticleDecision, DecideAnswer, DecisionError, decide
from knowledge_brain.maintenance.find_candidates import Candidate
from knowledge_brain.maintenance.prompts import DECIDE_OUTPUT_RULES, build_decide_system_prompt
from knowledge_brain.maintenance.receive_changes import ProductChange
from knowledge_brain.model_client import ModelError
from fake_services import FakeModel

CHANGE = ProductChange(
    id="CHG-T1",
    source="channel",
    published_at=datetime(2026, 12, 1, tzinfo=UTC),
    title="Higher limits",
    change_type="update",
    plans_affected=["Standard"],
    description="Standard now gets 500 actions per month.",
)
CANDIDATES = [
    Candidate("kb-1", 1, "Limits", "Automations", "Standard: 250 actions per month.\nPro: 1,000 actions."),
    Candidate("kb-2", 1, "Recipes", "Automations", "Pick a recipe and set its trigger."),
]
TODAY = date(2026, 12, 7)


def answer(*decisions: ArticleDecision, new: bool = False) -> DecideAnswer:
    return DecideAnswer(decisions=list(decisions), needs_new_article=new, new_article_reason="r")


UPDATE_1 = ArticleDecision(article_id="kb-1", evidence=["Standard: 250 actions per month."], reason="r", action="update")
NONE_2 = ArticleDecision(article_id="kb-2", evidence=[], reason="r", action="none")


def test_a_valid_answer_is_returned_and_the_prompt_holds_every_candidate() -> None:
    model = FakeModel([answer(UPDATE_1, NONE_2)])
    result = decide(model, CHANGE, CANDIDATES, TODAY)
    assert [d.action for d in result.decisions] == ["update", "none"]
    assert 'id="kb-1"' in model.prompts[0] and 'id="kb-2"' in model.prompts[0]
    assert "Today is 2026-12-07." in model.prompts[0]


def test_a_quote_across_a_line_break_still_matches() -> None:
    quote = ArticleDecision(
        article_id="kb-1", evidence=["Standard: 250 actions per month. Pro: 1,000 actions."], reason="r", action="update"
    )
    decide(FakeModel([answer(quote, NONE_2)]), CHANGE, CANDIDATES, TODAY)


@pytest.mark.parametrize(
    "bad_answer",
    [
        pytest.param(answer(UPDATE_1), id="missing a candidate"),
        pytest.param(answer(UPDATE_1, NONE_2, NONE_2), id="two decisions for one article"),
        pytest.param(
            answer(UPDATE_1, NONE_2, ArticleDecision(article_id="kb-99", evidence=[], reason="r", action="none")),
            id="an article that wasn't a candidate",
        ),
        pytest.param(
            answer(ArticleDecision(article_id="kb-1", evidence=[], reason="r", action="update"), NONE_2),
            id="update without evidence",
        ),
        pytest.param(
            answer(
                ArticleDecision(article_id="kb-1", evidence=["Standard: 300 actions per month."], reason="r", action="update"),
                NONE_2,
            ),
            id="evidence not in the article",
        ),
    ],
)
def test_an_answer_that_breaks_a_rule_is_refused(bad_answer: DecideAnswer) -> None:
    with pytest.raises(DecisionError):
        decide(FakeModel([bad_answer]), CHANGE, CANDIDATES, TODAY)


def test_a_failed_model_call_is_raised_as_a_model_error() -> None:
    with pytest.raises(ModelError):
        decide(FakeModel([], fail_on_call=1), CHANGE, CANDIDATES, TODAY)


def test_the_prompt_names_every_field_of_the_answer_and_no_other() -> None:
    # The prompt explains the fields; the class enforces them. They must not drift apart.
    explained = set(re.findall(r"^- (\w+):", DECIDE_OUTPUT_RULES, flags=re.MULTILINE))
    explained |= set(re.findall(r"with (\w+) in one sentence", DECIDE_OUTPUT_RULES))
    in_class = set(ArticleDecision.model_fields) | set(DecideAnswer.model_fields) - {"decisions"}
    assert explained == in_class
    assert all(field in build_decide_system_prompt() for field in in_class)
