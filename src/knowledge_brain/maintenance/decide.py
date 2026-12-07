"""Deciding which candidate articles a change makes wrong (maintenance/spec.md T-3 step 4).

One model call per change: the model reads the change and the K candidates and returns,
for each one, update / archive / none, plus whether a new article is needed. Code then
checks the answer before anything is drafted or saved, because the model only proposes:
- one decision per candidate, no invented IDs;
- every update or archive quotes evidence;
- every quote really is in the article, so a reason can't rest on a sentence the model made up.

The eval script calls this same function, so it measures the code that runs in the app.
"""

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel

from knowledge_brain.maintenance.find_candidates import Candidate
from knowledge_brain.maintenance.prompts import build_decide_system_prompt, build_decide_user_prompt
from knowledge_brain.maintenance.receive_changes import ProductChange
from knowledge_brain.model_client import ModelClient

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
    model: ModelClient, change: ProductChange, candidates: list[Candidate], today: date, step: str = "decide"
) -> DecideAnswer:
    """Ask the model about every candidate, then check the answer. Raises ModelError or DecisionError.

    `step` labels the call in model_calls, so eval runs can be told apart from the app's.
    """
    prompt = build_decide_user_prompt(
        [(c.article_id, c.title, c.category, c.body) for c in candidates],
        change.title,
        change.description,
        change.change_type,
        list(change.plans_affected),
        change.published_at.date(),
        today,
    )
    answer = model.ask(
        step=step,
        system=build_decide_system_prompt(),
        prompt=prompt,
        output_type=DecideAnswer,
        change_id=change.id,
    )
    check_answer(answer, candidates)
    return answer


def check_answer(answer: DecideAnswer, candidates: list[Candidate]) -> None:
    """Raise DecisionError on the first rule the answer breaks."""
    bodies = {c.article_id: c.body for c in candidates}
    decided = [d.article_id for d in answer.decisions]

    unknown = sorted(set(decided) - set(bodies))
    if unknown:
        raise DecisionError(f"decisions for articles that weren't candidates: {unknown}")
    if len(decided) != len(set(decided)):
        raise DecisionError("more than one decision for the same article")
    missing = sorted(set(bodies) - set(decided))
    if missing:
        raise DecisionError(f"no decision for: {missing}")

    for d in answer.decisions:
        if d.action != "none" and not d.evidence:
            raise DecisionError(f"{d.article_id}: {d.action} without evidence")
        body = _normalize(bodies[d.article_id])
        for quote in d.evidence:
            if _normalize(quote) not in body:
                raise DecisionError(f"{d.article_id}: evidence not found in the article")


def _normalize(text: str) -> str:
    # Line breaks and double spaces aren't meaningful in a quote; every other character is.
    return re.sub(r"\s+", " ", text).strip()
