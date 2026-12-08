"""The JSON endpoints the screens call (src/knowledge_brain/app/spec.md UT-3, UT-4).

Each route checks its input (UT-9), calls one function of maintenance/ or support_agent/,
and returns JSON with a status code. No SQL and no business rule here (test UI-27).
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, get_args

from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints, model_validator

from knowledge_brain.core.db import connect
from knowledge_brain.core.live_articles import Gap, GapReason, list_gaps, record_gap
from knowledge_brain.core.models import Embedder, ModelClient
from knowledge_brain.maintenance import screens
from knowledge_brain.maintenance.articles import Category
from knowledge_brain.maintenance.changes import ManualChangeForm, ProductChange, save_manual_change
from knowledge_brain.maintenance.learning.lessons import LessonResult, LessonRow, delete_lesson, learn, lesson_list
from knowledge_brain.maintenance.proposals.process import (
    claim_for_retry,
    mark_not_relevant,
    process_change,
    process_received_changes,
)
from knowledge_brain.maintenance.review import (
    NOT_FOUND,
    Content,
    Result,
    accept_proposal,
    archive_article,
    edit_article,
    reject_proposal,
)
from knowledge_brain.support_agent.agent import Turn, answer_question

log = logging.getLogger("knowledge_brain.api")

# Fixed texts for the refusals decided here (UT-4); the rest come from review.py.
NOT_RETRYABLE = "Only a blocked or failed change can be retried."
STILL_BLOCKED = "This change still waits for proposals that are pending."
NOT_CLOSABLE = "Only a blocked or failed change can be marked Not relevant."

# UT-4: the HTTP status for each outcome of an action.
STATUS_BY_OUTCOME = {
    "accepted": 200, "rejected": 200, "saved": 200, "archived": 200,
    "outdated": 409, "refused": 409,  # the state didn't allow it: show the message, reload
    "failed": 503,  # a call to another service failed: retry
}

# ---------------------------------------------------------------------------
# What the screens send (UT-9: every text has a limit)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Body = Annotated[str, StringConstraints(min_length=1, max_length=20_000)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class ArticleContent(BaseModel):
    """The editor's four fields (U-10)."""

    title: Title
    category: Category
    tags: list[Tag] = Field(default_factory=list, max_length=10)
    body: Body

    def to_content(self) -> Content:
        return Content(self.title, self.category, self.tags, self.body)


class WhoBody(BaseModel):
    who: Name


class AcceptBody(WhoBody):
    edited: ArticleContent | None = None  # present for edit-and-accept
    lesson: Reason | None = None  # edit-and-accept only (learning/spec.md M-36)

    @model_validator(mode="after")
    def lesson_needs_an_edit(self) -> "AcceptBody":
        if self.lesson and self.edited is None:
            raise ValueError("a lesson goes with edit-and-accept only")
        return self


class ReasonBody(WhoBody):
    reason: Reason | None = None  # reject, or Not relevant: optional


class EditBody(ArticleContent):
    who: Name


class TurnIn(BaseModel):
    question: Annotated[str, StringConstraints(max_length=1000)]
    reply_text: Annotated[str, StringConstraints(max_length=5000)]


class GapBody(BaseModel):
    """A declined question the support agent chose to add (U-16 Yes)."""

    question: Question
    reason: GapReason


class AskBody(BaseModel):
    question: Question
    history: list[TurnIn] = Field(default_factory=list, max_length=20)


# ---------------------------------------------------------------------------
# What the ask screen gets back (U-16: no quotes, UL-4)


@dataclass(frozen=True)
class AskSource:
    number: int
    article_id: str
    title: str
    link: str


@dataclass(frozen=True)
class AskReply:
    kind: Literal["answered", "chat", "declined", "failed"]
    question: str  # the full question the agent answered (A-8)
    text: str
    sources: list[AskSource]
    gap_reason: GapReason | None  # declined only: what Yes sends to POST /api/gaps


# ---------------------------------------------------------------------------


def build_api(
    database_url: str | None,
    get_embedder: Callable[[], Embedder],
    get_model: Callable[[], ModelClient],
) -> APIRouter:
    """The /api routes. The embedder and model are passed as getters: they exist only once the
    app has started, and the model is built on first use (tests pass fakes)."""
    api = APIRouter(prefix="/api")

    def process_waiting_changes() -> None:
        """Background task (UT-6): process every received change."""
        _logged(lambda: process_received_changes(database_url, get_embedder(), get_model()))

    def process_retried(change_id: str) -> None:
        _logged(lambda: process_change(database_url, get_embedder(), get_model(), change_id))

    # --- Queue and changes ---------------------------------------------------

    @api.get("/history")
    def get_history() -> list[screens.HistoryRow]:
        with connect(database_url) as conn:
            return screens.history(conn)

    @api.get("/queue")
    def get_queue() -> screens.Queue:
        with connect(database_url) as conn:
            return screens.queue(conn)

    @api.get("/changes/{change_id}")
    def get_change(change_id: str) -> screens.ChangePage:
        with connect(database_url) as conn:
            page = screens.change_page(conn, change_id)
        if page is None:
            raise HTTPException(404, NOT_FOUND)
        return page

    @api.post("/changes", status_code=201)
    def submit_manual_change(form: ManualChangeForm, background: BackgroundTasks) -> ProductChange:
        """A change described by a person (M-4), processed right after the answer is sent (U-14, UT-6)."""
        with connect(database_url) as conn:
            change = save_manual_change(conn, form)
        background.add_task(process_waiting_changes)
        return change

    @api.post("/changes/{change_id}/retry", status_code=202)
    def retry(change_id: str, background: BackgroundTasks) -> dict[str, str]:
        # The claim answers at once whether it was taken; the slow part runs after (UT-6).
        if claim_for_retry(database_url, change_id):
            background.add_task(process_retried, change_id)
            return {"outcome": "processing", "message": ""}
        with connect(database_url) as conn:
            status = screens.change_status(conn, change_id)
            blocked = screens.blocked_change(conn, change_id)
        if status is None:
            raise HTTPException(404, NOT_FOUND)
        if blocked is not None:
            waits_for = [b.proposal_id for b in blocked.blockers if b.status == "pending"]
            return _json(409, {"outcome": "refused", "message": STILL_BLOCKED, "waits_for": waits_for})
        return _json(409, {"outcome": "refused", "message": NOT_RETRYABLE})

    @api.post("/changes/{change_id}/not-relevant")
    def not_relevant(change_id: str, body: ReasonBody) -> dict[str, str]:
        if mark_not_relevant(database_url, change_id, body.who, body.reason or None):
            return {"outcome": "closed", "message": ""}
        with connect(database_url) as conn:
            if screens.change_status(conn, change_id) is None:
                raise HTTPException(404, NOT_FOUND)
        return _json(409, {"outcome": "refused", "message": NOT_CLOSABLE})

    # --- Proposals -----------------------------------------------------------

    # The decision is saved first; only then, if the reviewer wrote something, is a lesson learned
    # from it (learning/spec.md LT-3, M-44). The status code is the decision's, even if learning failed.

    @api.post("/proposals/{proposal_id}/accept")
    def accept(proposal_id: int, body: AcceptBody) -> JSONResponse:
        edited = body.edited.to_content() if body.edited else None
        result = accept_proposal(database_url, get_embedder(), proposal_id, body.who, edited)
        lesson = None
        if result.outcome == "accepted" and body.lesson:
            lesson = learn(database_url, get_model(), proposal_id, body.who, "edit", body.lesson)
        return _result(result, lesson)

    @api.post("/proposals/{proposal_id}/reject")
    def reject(proposal_id: int, body: ReasonBody) -> JSONResponse:
        result = reject_proposal(database_url, proposal_id, body.who, body.reason or None)
        lesson = None
        if result.outcome == "rejected" and body.reason:
            lesson = learn(database_url, get_model(), proposal_id, body.who, "reject", body.reason)
        return _result(result, lesson)

    # --- Lessons (learning/spec.md M-43) --------------------------------------

    @api.get("/lessons")
    def lessons() -> list[LessonRow]:
        with connect(database_url) as conn:
            return lesson_list(conn)

    @api.post("/lessons/{lesson_id}/delete")
    def remove_lesson(lesson_id: int, body: WhoBody) -> dict[str, str]:
        if not delete_lesson(database_url, lesson_id, body.who):
            raise HTTPException(404, NOT_FOUND)
        return {"outcome": "deleted", "message": ""}

    # --- Articles ------------------------------------------------------------

    @api.get("/categories")
    def categories() -> list[str]:
        return list(get_args(Category))

    @api.get("/articles")
    def articles(q: str | None = None, category: str | None = None, by: screens.SearchBy = "text") -> list[screens.ArticleRow]:
        # FastAPI checks `by` against the Literal: anything but "text" or "id" is a 422.
        with connect(database_url) as conn:
            return screens.article_list(conn, (q or "").strip()[:200] or None, category or None, by)

    @api.get("/articles/{article_id}")
    def article(article_id: str) -> screens.ArticlePage:
        with connect(database_url) as conn:
            page = screens.article_page(conn, article_id)
        if page is None:
            raise HTTPException(404, NOT_FOUND)
        return page

    @api.put("/articles/{article_id}")
    def edit(article_id: str, body: EditBody) -> JSONResponse:
        return _result(edit_article(database_url, get_embedder(), article_id, body.who, body.to_content()))

    @api.get("/articles/{article_id}/versions")
    def versions(article_id: str) -> list[screens.VersionRow]:
        with connect(database_url) as conn:
            rows = screens.article_versions(conn, article_id)
        if rows is None:
            raise HTTPException(404, NOT_FOUND)
        return rows

    @api.get("/articles/{article_id}/versions/{version}")
    def version(article_id: str, version: int) -> screens.VersionPage:
        with connect(database_url) as conn:
            page = screens.version_page(conn, article_id, version)
        if page is None:
            raise HTTPException(404, NOT_FOUND)
        return page

    @api.post("/articles/{article_id}/archive")
    def archive(article_id: str, body: WhoBody) -> JSONResponse:
        return _result(archive_article(database_url, article_id, body.who))

    # --- Gaps and ask --------------------------------------------------------

    @api.get("/gaps")
    def gaps() -> list[Gap]:
        with connect(database_url) as conn:
            return list_gaps(conn)

    @api.post("/gaps", status_code=201)
    def add_gap(body: GapBody) -> dict[str, str]:
        with connect(database_url) as conn:
            record_gap(conn, body.question, body.reason)
        return {"status": "added"}

    @api.post("/ask")
    def ask(body: AskBody) -> AskReply:
        """One question in a conversation the screen keeps. Never fails: a failure is a reply (A-6)."""
        history = [Turn(t.question, t.reply_text) for t in body.history]
        reply = answer_question(database_url, get_embedder(), get_model(), body.question, datetime.now(UTC).date(), history)
        sources = [AskSource(s.number, s.article_id, s.title, s.link) for s in reply.sources]
        return AskReply(reply.kind, reply.question, reply.text, sources, reply.gap_reason)

    return api


def _result(result: Result, lesson: LessonResult | None = None) -> JSONResponse:
    status = 404 if result.message == NOT_FOUND else STATUS_BY_OUTCOME[result.outcome]
    # `lesson` is what was learned from the reviewer's words, or null (M-42).
    return _json(status, {**jsonable_encoder(result), "lesson": jsonable_encoder(lesson)})


def _json(status: int, content: Any) -> JSONResponse:
    return JSONResponse(status_code=status, content=jsonable_encoder(content))


def _logged(task: Callable[[], object]) -> None:
    """Run a background task (UT-6). Never raises: there is no request left to answer, so a failure is logged by type."""
    try:
        task()
    except Exception as exc:
        log.error("Background processing failed (%s).", type(exc).__name__)
