"""Drafting the edits for an article to update (maintenance/spec.md T-3 steps 5 and 6, T-4).

One model call per article: it returns find/replace edits (D-12), never a rewritten body.
Code then checks every edit can be applied unambiguously (step 6): each find appears
exactly once in the article, and no two edits touch the same text. Applying the edits
changes only the found text; every other character stays identical, so the reviewer's
diff shows exactly what changes.
"""

from datetime import date

from pydantic import BaseModel

from knowledge_brain.maintenance.decide import ArticleDecision
from knowledge_brain.maintenance.find_candidates import Candidate
from knowledge_brain.maintenance.prompts import build_draft_system_prompt, build_draft_user_prompt
from knowledge_brain.maintenance.receive_changes import ProductChange
from knowledge_brain.model_client import ModelClient


class Edit(BaseModel):
    find: str
    replace: str


class DraftEdits(BaseModel):
    edits: list[Edit]
    reason: str


class EditError(Exception):
    """The edits can't be applied unambiguously to the article."""


def draft_update(
    model: ModelClient,
    change: ProductChange,
    article: Candidate,
    today: date,
    decision: ArticleDecision | None = None,
    step: str = "draft",
) -> DraftEdits:
    """Ask the model for edits to one article, then check they apply. Raises ModelError or EditError.

    With `decision`, the model also sees the decide step's evidence and reason.
    """
    prompt = build_draft_user_prompt(
        (article.article_id, article.title, article.category, article.body),
        change.title,
        change.description,
        change.change_type,
        list(change.plans_affected),
        change.published_at.date(),
        today,
        evidence=decision.evidence if decision else None,
        decision_reason=decision.reason if decision else None,
    )
    draft = model.ask(
        step=step,
        system=build_draft_system_prompt(),
        prompt=prompt,
        output_type=DraftEdits,
        change_id=change.id,
    )
    locate_edits(article.body, draft.edits)
    return draft


def locate_edits(body: str, edits: list[Edit]) -> list[tuple[int, int, str]]:
    """Where each edit applies, as (start, end, replace), sorted by position. Raises EditError.

    Exact match, no normalizing: the text found is the text replaced, so it must be exact.
    """
    if not edits:
        raise EditError("no edits")
    spans: list[tuple[int, int, str]] = []
    for number, edit in enumerate(edits, start=1):
        if not edit.find:
            raise EditError(f"edit {number}: empty find")
        count = body.count(edit.find)
        if count == 0:
            raise EditError(f"edit {number}: find text not in the article")
        if count > 1:
            raise EditError(f"edit {number}: find text appears {count} times")
        start = body.index(edit.find)
        spans.append((start, start + len(edit.find), edit.replace))
    spans.sort()
    for (_, end, _), (next_start, _, _) in zip(spans, spans[1:]):
        if next_start < end:
            raise EditError("two edits overlap")
    return spans


def apply_edits(body: str, edits: list[Edit]) -> str:
    """The body with the edits applied. Raises EditError if any edit can't apply."""
    result = body
    # From the last edit to the first, so earlier positions stay valid.
    for start, end, replace in reversed(locate_edits(body, edits)):
        result = result[:start] + replace + result[end:]
    return result
