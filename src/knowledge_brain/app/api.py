"""The JSON endpoints the screens call (src/knowledge_brain/app/spec.md UT-3, UT-4).

Each route checks its input (Pydantic, with the limits of UT-9), calls one function of
maintenance/ or support_agent/, and turns the result into JSON with a status code. No SQL
and no business rule here (test UI-27): the screens are a thin front (D-33), and so is this.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Literal, get_args

from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints

from knowledge_brain.core.db import connect
from knowledge_brain.core.embedder import Embedder
from knowledge_brain.core.live_articles import Gap, list_gaps
from knowledge_brain.core.model_client import ModelClient
from knowledge_brain.maintenance import screens
from knowledge_brain.maintenance.draft import Category
from knowledge_brain.maintenance.process_change import (
    blocked_changes,
    claim_for_retry,
    mark_not_relevant,
    process_change,
    process_received_changes,
)
from knowledge_brain.maintenance.receive_changes import ManualChangeForm, ProductChange, save_manual_change
from knowledge_brain.maintenance.review import (
    BAD_RESTORE,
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


class ReasonBody(WhoBody):
    reason: Reason | None = None  # reject, or Not relevant: optional


class EditBody(ArticleContent):
    who: Name
    restored_from: int | None = None  # set when the editor was filled from an earlier version (M-18)


class TurnIn(BaseModel):
    question: Annotated[str, StringConstraints(max_length=1000)]
    reply_text: Annotated[str, StringConstraints(max_length=5000)]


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
    kind: Literal["answered", "declined", "failed"]
    question: str  # the full question the agent answered (A-8)
    text: str
    sources: list[AskSource]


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
        """Background task (D-34): process every received change. Never raises; a failure is logged by type."""
        try:
            process_received_changes(database_url, get_embedder(), get_model())
        except Exception as exc:
            log.error("Background processing failed (%s).", type(exc).__name__)

    def process_retried(change_id: str) -> None:
        try:
            process_change(database_url, get_embedder(), get_model(), change_id)
        except Exception as exc:
            log.error("Background retry of %s failed (%s).", change_id, type(exc).__name__)

    # --- Queue and changes ---------------------------------------------------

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
        """A change described by a person (M-4), processed right after the answer is sent (U-14, D-34)."""
        with connect(database_url) as conn:
            change = save_manual_change(conn, form)
        background.add_task(process_waiting_changes)
        return change

    @api.post("/changes/{change_id}/retry", status_code=202)
    def retry(change_id: str, background: BackgroundTasks) -> dict[str, str]:
        # The claim answers at once whether it was taken; the slow part runs after (D-34).
        if claim_for_retry(database_url, change_id):
            background.add_task(process_retried, change_id)
            return {"outcome": "processing", "message": ""}
        with connect(database_url) as conn:
            status = screens.change_status(conn, change_id)
            blocked = next((b for b in blocked_changes(conn) if b.change_id == change_id), None)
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

    @api.post("/proposals/{proposal_id}/accept")
    def accept(proposal_id: int, body: AcceptBody) -> JSONResponse:
        edited = body.edited.to_content() if body.edited else None
        return _result(accept_proposal(database_url, get_embedder(), proposal_id, body.who, edited))

    @api.post("/proposals/{proposal_id}/reject")
    def reject(proposal_id: int, body: ReasonBody) -> JSONResponse:
        return _result(reject_proposal(database_url, proposal_id, body.who, body.reason or None))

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
        return _result(edit_article(database_url, get_embedder(), article_id, body.who, body.to_content(), body.restored_from))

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

    @api.post("/ask")
    def ask(body: AskBody) -> AskReply:
        """One question in a conversation the screen keeps (D-31). Never fails: a failure is a reply (A-6)."""
        history = [Turn(t.question, t.reply_text) for t in body.history]
        reply = answer_question(database_url, get_embedder(), get_model(), body.question, date.today(), history)
        sources = [AskSource(s.number, s.article_id, s.title, s.link) for s in reply.sources]
        return AskReply(reply.kind, reply.question, reply.text, sources)

    return api


def _result(result: Result) -> JSONResponse:
    # Two refusals are about the request, not the state: an unknown article, and a restore of a version
    # that can't be restored (the live one, or one that doesn't exist).
    status = {NOT_FOUND: 404, BAD_RESTORE: 422}.get(result.message, STATUS_BY_OUTCOME[result.outcome])
    return _json(status, result)


def _json(status: int, content: Any) -> JSONResponse:
    return JSONResponse(status_code=status, content=jsonable_encoder(content))
