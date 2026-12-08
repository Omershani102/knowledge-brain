"""Deciding which candidate articles a change makes wrong (src/knowledge_brain/maintenance/spec.md T-3 step 4).

One model call per change: update / archive / none for each candidate, and whether a new
article is needed. Code checks one decision per candidate and evidence for every update or
archive. The quotes aren't matched here: the draft's find text must match the article exactly.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel

from knowledge_brain.core.models import ModelClient
from knowledge_brain.maintenance.changes import ProductChange
from knowledge_brain.maintenance.proposals.candidates import Candidate
from knowledge_brain.maintenance.proposals.prompts import build_decide_system_prompt, build_decide_user_prompt

Action = Literal["update", "archive", "none"]


class ArticleDecision(BaseModel):
    # Field order is the order the model writes them: evidence and reason before the label.
    article_id: str
    evidence: list[str]
    reason: str
    action: Action


class DecideAnswer(BaseModel):
    decisions: list[ArticleDecision]
    needs_new_article: bool
    new_article_reason: str


class DecisionError(Exception):
    """The model's answer has the right shape but breaks a rule code can check."""


def decide(
    model: ModelClient,
    change: ProductChange,
    candidates: list[Candidate],
    today: date,
    step: str = "decide",
    lessons: str = "",
) -> DecideAnswer:
    """Ask the model about every candidate, then check the answer. Raises ModelError or DecisionError.

    `step` labels the call in model_calls, so eval runs can be told apart from the app's.
    `lessons` is the reviewers' lessons document (learning/spec.md LT-5), empty when there are none.
    """
    prompt = build_decide_user_prompt([(c.article_id, c.title, c.category, c.body) for c in candidates], change, today)
    answer = model.ask(
        step=step,
        system=build_decide_system_prompt(lessons),
        prompt=prompt,
        output_type=DecideAnswer,
        change_id=change.id,
    )
    check_decisions(answer, candidates)
    return answer


def check_decisions(answer: DecideAnswer, candidates: list[Candidate]) -> None:
    """Raise DecisionError on the first rule the answer breaks."""
    candidate_ids = {c.article_id for c in candidates}
    decided = [d.article_id for d in answer.decisions]

    unknown = sorted(set(decided) - candidate_ids)
    if unknown:
        raise DecisionError(f"decisions for articles that weren't candidates: {unknown}")
    if len(decided) != len(set(decided)):
        raise DecisionError("more than one decision for the same article")
    missing = sorted(candidate_ids - set(decided))
    if missing:
        raise DecisionError(f"no decision for: {missing}")

    for d in answer.decisions:
        if d.action != "none" and not d.evidence:
            raise DecisionError(f"{d.article_id}: {d.action} without evidence")
