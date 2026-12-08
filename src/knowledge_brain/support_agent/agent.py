"""The support agent: one question in, one reply out (support_agent/spec.md T-1).

A workflow, not an agent loop:
0. Rewrite a follow-up as a full question (model).
1. Search the live articles (code).
2. Answer with exact quotes (model).
3. Verify every quote is in its article (code); one retry, then a decline.
4. Reply: an answer with sources, a decline recorded as a gap, or a failure.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from pydantic import BaseModel

from knowledge_brain.core.config import get_settings
from knowledge_brain.core.db import connect
from knowledge_brain.core.live_articles import GapReason, LiveArticle, search_articles
from knowledge_brain.core.models import Embedder, ModelClient, ModelError
from knowledge_brain.support_agent.prompts import (
    build_answer_system_prompt,
    build_answer_user_prompt,
    build_rewrite_system_prompt,
    build_rewrite_user_prompt,
)

log = logging.getLogger("knowledge_brain.agent")

# Fixed texts: the asker sees these, never internal details (A-6).
DECLINED = "The help-center articles don't answer this question, so there's no answer to give. Add it to the gaps list for the enablement team?"
FAILED = "Couldn't answer right now. Try again."

# A follow-up rarely leans further back; this bounds the rewrite prompt (T-0).
MAX_HISTORY_TURNS = 6


class StandaloneQuestion(BaseModel):
    question: str


class Citation(BaseModel):
    article_id: str
    quote: str


class AnswerDraft(BaseModel):
    # Field order is the order the model writes them: quotes, then the answer, then the label.
    citations: list[Citation]
    answer: str
    reason: str
    status: Literal["answered", "not_covered", "chat"]


@dataclass(frozen=True)
class Source:
    """One citation as the asker sees it: marker [number] in the text points here."""

    number: int
    article_id: str
    title: str
    link: str
    quote: str


@dataclass(frozen=True)
class Turn:
    """One earlier exchange in the conversation, as the screen showed it."""

    question: str
    reply_text: str


@dataclass(frozen=True)
class Reply:
    kind: Literal["answered", "chat", "declined", "failed"]
    text: str
    # The full question the agent answered (A-8): the rewrite of a follow-up, or the question as asked.
    question: str
    sources: list[Source] = field(default_factory=list)
    # Set only on a decline: what a Yes records as the gap (T-5). The agent itself records nothing.
    gap_reason: GapReason | None = None


def answer_question(
    database_url: str | None,
    embedder: Embedder,
    model: ModelClient,
    question: str,
    today: date,
    history: Sequence[Turn] = (),
    k: int | None = None,
    step_prefix: str = "answer",
) -> Reply:
    """Answer one question in a conversation from the live articles. Never raises: a failure is a Reply (A-6).

    `history` is the conversation so far, oldest first. `k` and `step_prefix` are for the evals.
    """
    settings = get_settings()
    if history:
        try:
            question = rewrite_question(model, history, question, step=f"{step_prefix}_rewrite")
        except ModelError as exc:
            log.warning("rewrite model call failed: %s", exc)
            return Reply("failed", FAILED, question)
    try:
        with connect(database_url) as conn:
            articles = search_articles(
                conn, embedder, question, settings.search_method, k or settings.answer_search_k
            )
    except Exception as exc:
        log.warning("answer search failed: %s", type(exc).__name__)
        return Reply("failed", FAILED, question)

    if not articles:
        # Nothing to answer from: a decline, with no model call (Ans-8).
        return _decline(question, "not_covered")

    as_input = [(a.article_id, a.title, a.body) for a in articles]
    try:
        draft = model.ask(
            step=step_prefix,
            system=build_answer_system_prompt(),
            prompt=build_answer_user_prompt(as_input, question, today),
            output_type=AnswerDraft,
        )
        problems = verify(draft, articles)
        if problems:
            draft = model.ask(
                step=f"{step_prefix}_retry",
                system=build_answer_system_prompt(),
                prompt=build_answer_user_prompt(as_input, question, today, previous_attempt=_describe(draft, problems)),
                output_type=AnswerDraft,
            )
            problems = verify(draft, articles)
    except ModelError as exc:
        log.warning("answer model call failed: %s", exc)
        return Reply("failed", FAILED, question)

    if problems:
        return _decline(question, "not_verified")
    if draft.status == "not_covered":
        return _decline(question, "not_covered")
    if draft.status == "chat":
        return Reply("chat", draft.answer.strip(), question)
    return Reply("answered", draft.answer, question, _sources(draft, articles))


def rewrite_question(model: ModelClient, history: Sequence[Turn], question: str, step: str = "rewrite") -> str:
    """The last question written out in full, from the last MAX_HISTORY_TURNS turns. Raises ModelError."""
    recent = [(t.question, t.reply_text) for t in history[-MAX_HISTORY_TURNS:]]
    rewritten = model.ask(
        step=step,
        system=build_rewrite_system_prompt(),
        prompt=build_rewrite_user_prompt(recent, question),
        output_type=StandaloneQuestion,
    )
    # An empty rewrite would search for nothing; the question as asked is the safer input.
    return rewritten.question.strip() or question


def verify(draft: AnswerDraft, articles: list[LiveArticle]) -> list[str]:
    """What code can check in an answered draft (T-4); an empty list means it passes.

    Each problem is a sentence the retry prompt shows the model, naming what failed.
    A not_covered draft has nothing to check. A chat draft must carry no product facts (A-9).
    """
    if draft.status == "not_covered":
        return []
    if draft.status == "chat":
        return _verify_chat(draft)
    problems: list[str] = []
    if not draft.citations:
        problems.append("The answer has no citations; every fact needs one.")
    if not draft.answer.strip():
        problems.append("The answer is empty.")
    for marker in sorted({int(n) for n in re.findall(r"\[(\d+)\]", draft.answer)}):
        if not 1 <= marker <= len(draft.citations):
            problems.append(f"The marker [{marker}] points to no citation; there are {len(draft.citations)}.")
    bodies = {a.article_id: _normalize(a.body) for a in articles}
    for number, citation in enumerate(draft.citations, start=1):
        if citation.article_id not in bodies:
            problems.append(f"Citation [{number}] names {citation.article_id}, which is not one of the articles provided.")
        elif not _normalize(citation.quote):
            problems.append(f"Citation [{number}] has an empty quote.")
        elif _normalize(citation.quote) not in bodies[citation.article_id]:
            problems.append(f'Citation [{number}]: the quote "{citation.quote}" is not in {citation.article_id} word for word.')
    return problems


def _verify_chat(draft: AnswerDraft) -> list[str]:
    # A fact without a source is exactly what the quote check exists to stop, so small talk may hold none.
    problems: list[str] = []
    if draft.citations:
        problems.append("A chat reply has no citations; if the message asks about TaskFlow, answer it or set not_covered.")
    if re.search(r"\[\d+\]", draft.answer):
        problems.append("A chat reply has no [n] markers; it states no facts about TaskFlow.")
    if not draft.answer.strip():
        problems.append("The chat reply is empty.")
    return problems


def _normalize(text: str) -> str:
    # Markdown marks, spacing and case are not part of what a quote says; without this,
    # "Pro ($19)" fails against "**Pro** ($19)".
    text = re.sub(r"[*_`]", "", text)
    return re.sub(r"\s+", " ", text).strip().casefold()


def _describe(draft: AnswerDraft, problems: list[str]) -> str:
    return f"Your earlier output:\n{draft.model_dump_json()}\n\nWhat failed the check:\n" + "\n".join(
        f"- {p}" for p in problems
    )


def _sources(draft: AnswerDraft, articles: list[LiveArticle]) -> list[Source]:
    titles = {a.article_id: a.title for a in articles}
    return [
        Source(number, c.article_id, titles[c.article_id], f"/articles/{c.article_id}", c.quote)
        for number, c in enumerate(draft.citations, start=1)
    ]


def _decline(question: str, reason: GapReason) -> Reply:
    # Not recorded here: the support agent decides whether it is a real gap (T-5).
    return Reply("declined", DECLINED, question, gap_reason=reason)
