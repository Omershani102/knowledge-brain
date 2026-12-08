"""Drafting proposals: edits for an article to update, or a whole new article (T-3 steps 5 and 6, T-4).

One model call per article: it returns find/replace edits (D-12), never a rewritten body.
Code then checks every edit can be applied unambiguously (step 6): each find appears
exactly once in the article, and no two edits touch the same text. Applying the edits
changes only the found text; every other character stays identical, so the reviewer's
diff shows exactly what changes.
"""

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel

from knowledge_brain.maintenance.decide import ArticleDecision
from knowledge_brain.maintenance.find_candidates import Candidate
from knowledge_brain.maintenance.prompts import (
    build_draft_system_prompt,
    build_draft_user_prompt,
    build_new_article_system_prompt,
    build_new_article_user_prompt,
)
from knowledge_brain.maintenance.receive_changes import ProductChange
from knowledge_brain.core.model_client import ModelClient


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
    lessons: str = "",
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
        system=build_draft_system_prompt(lessons),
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


# ---------------------------------------------------------------------------
# A new article. The model is told the format (prompts.NEW_ARTICLE_FORMAT) and shown an
# example; code then checks the same rules, because "looks like the other articles" is
# something code can decide. The 30 seed articles all pass these checks (tested).

Category = Literal["Boards", "Views", "Automations", "Integrations", "Plans & Billing"]

TITLE_CHARS = (3, 80)
TAG_COUNT = (3, 6)
BODY_WORDS = (80, 250)
TAG_PATTERN = re.compile(r"^[a-z0-9]+( [a-z0-9]+){0,2}$")
NUMBERED_LINE = re.compile(r"^(\d+)\. ")


class NewArticleDraft(BaseModel):
    title: str
    category: Category
    tags: list[str]
    body: str
    # What the change doesn't say, for the reviewer to find out (M-27); never guessed into the body.
    open_questions: list[str]
    reason: str


class FormatError(Exception):
    """The new article doesn't follow the help center's format."""


def draft_new_article(
    model: ModelClient,
    change: ProductChange,
    existing: list[tuple[str, str, str]],
    why_needed: str,
    today: date,
    step: str = "draft_new_article",
    lessons: str = "",
) -> NewArticleDraft:
    """Ask the model for a new article, then check its format. Raises ModelError or FormatError.

    `existing` holds (id, title, category) of the live articles, for style and to avoid repeats.
    """
    prompt = build_new_article_user_prompt(
        existing,
        change.title,
        change.description,
        change.change_type,
        list(change.plans_affected),
        change.published_at.date(),
        today,
        why_needed,
    )
    draft = model.ask(
        step=step,
        system=build_new_article_system_prompt(lessons),
        prompt=prompt,
        output_type=NewArticleDraft,
        change_id=change.id,
    )
    problems = format_problems(draft.title, draft.tags, draft.body, [title for _, title, _ in existing])
    if problems:
        raise FormatError("; ".join(problems))
    return draft


def format_problems(title: str, tags: list[str], body: str, existing_titles: list[str]) -> list[str]:
    """Every format rule the article breaks; empty if none. The category is checked by its type."""
    problems: list[str] = []

    if not TITLE_CHARS[0] <= len(title) <= TITLE_CHARS[1]:
        problems.append(f"title length {len(title)}, expected {TITLE_CHARS[0]}-{TITLE_CHARS[1]}")
    if title.endswith(".") or re.search(r"[*_`#\n]", title):
        problems.append("title ends with a full stop or has Markdown")
    if title.casefold() in {t.casefold() for t in existing_titles}:
        problems.append("title repeats an existing article")

    if not TAG_COUNT[0] <= len(tags) <= TAG_COUNT[1]:
        problems.append(f"{len(tags)} tags, expected {TAG_COUNT[0]}-{TAG_COUNT[1]}")
    if bad := [tag for tag in tags if not TAG_PATTERN.match(tag)]:
        problems.append(f"tags not lowercase words: {bad}")
    if len(set(tags)) != len(tags):
        problems.append("repeated tags")

    words = len(body.split())
    if not BODY_WORDS[0] <= words <= BODY_WORDS[1]:
        problems.append(f"body has {words} words, expected {BODY_WORDS[0]}-{BODY_WORDS[1]}")
    lines = body.splitlines()
    if lines and (lines[0].startswith(("- ", "* ")) or NUMBERED_LINE.match(lines[0])):
        problems.append("body starts with a list instead of a sentence")
    if any(line.startswith("#") for line in lines):
        problems.append("body has a # heading")
    if re.search(r"https?://|www\.|\]\(", body):
        problems.append("body has a link")
    if re.search(r"</?[a-zA-Z][^>]*>", body):
        problems.append("body has HTML")
    if "```" in body or any(line.lstrip().startswith("|") for line in lines):
        problems.append("body has a code block or table")
    if any(line.startswith("* ") for line in lines):
        problems.append('list items must start with "- "')
    if unclosed := [line for line in lines if line.count("**") % 2]:
        problems.append(f"bold not closed on {len(unclosed)} line(s)")
    if "\n\n\n" in body:
        problems.append("more than one empty line in a row")
    problems += _numbering_problems(lines)
    return problems


def _numbering_problems(lines: list[str]) -> list[str]:
    """Each run of numbered lines must count 1, 2, 3, ...

    Blank lines and indented lines (a sub-list under a step, as in kb-012) don't end the run.
    """
    expected = 1
    for line in lines:
        match = NUMBERED_LINE.match(line)
        if match:
            if int(match.group(1)) != expected:
                return [f"numbered list goes {expected - 1} -> {match.group(1)}"]
            expected += 1
        elif line.strip() and not line.startswith((" ", "\t")):
            expected = 1
    return []
