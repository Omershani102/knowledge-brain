"""Processing one change end to end (src/knowledge_brain/maintenance/spec.md T-3 steps 3 to 7, M-5, M-11).

search -> decide -> check for pending proposals -> draft -> save.

Model calls run outside any transaction; only the final save is one, so all proposals and the
'processed' status are written together or not at all. A failure sets the change to 'failed',
ready to retry (M-5). A change that would touch an article already waiting for review is
'blocked' instead (M-26).
"""

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import psycopg
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from knowledge_brain.core.config import get_settings
from knowledge_brain.core.db import connect
from knowledge_brain.core.models import Embedder, ModelClient, ModelError
from knowledge_brain.maintenance.changes import ProductChange, claim_change
from knowledge_brain.maintenance.learning.lessons import active_lessons, lessons_document
from knowledge_brain.maintenance.proposals.candidates import Candidate, find_candidates
from knowledge_brain.maintenance.proposals.decide import DecideAnswer, DecisionError, decide
from knowledge_brain.maintenance.proposals.draft import EditError, FormatError, draft_new_article, draft_update

log = logging.getLogger("knowledge_brain.process")

# What the reviewer sees. Fixed text: no model output, exception message or secret reaches the UI (Prop-10).
FAILED_SUMMARY = "Proposal failed. Retry."

class ChangeBlocked(Exception):
    """An article the change must touch already has a pending proposal from another change (M-26)."""

    def __init__(self, proposal_ids: list[int]) -> None:
        super().__init__(f"blocked by proposals {proposal_ids}")
        self.proposal_ids = proposal_ids


class StaleArticle(Exception):
    """An article changed (manual edit or archive) while the change was being drafted (Prop-13)."""

    def __init__(self) -> None:
        super().__init__("an article changed while drafting")


# Our own errors carry messages we wrote, safe to log. Anything else is logged by type only,
# since driver and SDK messages can carry hosts, URLs or keys.
SAFE_TO_LOG = (DecisionError, EditError, FormatError, ModelError, StaleArticle)


@dataclass(frozen=True)
class Proposal:
    kind: str  # 'update', 'archive' or 'new'
    article_id: str | None
    base_version: int | None
    reason: str
    edits: list[dict[str, str]] | None = None
    new_article: dict[str, Any] | None = None
    open_questions: list[str] | None = None


def process_change(
    database_url: str | None,
    embedder: Embedder,
    model: ModelClient,
    change_id: str,
    today: date | None = None,
) -> bool:
    """Run steps 3 to 7 for a change already claimed ('processing').

    Returns True if processed; False if it failed or is blocked (its status says which).
    """
    today = today or datetime.now(UTC).date()
    try:
        settings = get_settings()
        with connect(database_url) as conn:
            change = load_change(conn, change_id)
            candidates = find_candidates(
                conn, embedder, change.id, change.title, change.description, settings.search_method, settings.search_k
            )
            existing = [
                (row["id"], row["title"], row["category"])
                for row in conn.execute("SELECT id, title, category FROM live_articles ORDER BY id")
            ]
            # Read once, so every call of this change sees the same lessons (learning/spec.md LT-5).
            lessons = lessons_document(active_lessons(conn))
        if not candidates:
            proposals: list[Proposal] = []
        else:
            answer = decide(model, change, candidates, today, lessons=lessons)
            # Step 4b: checked before drafting, so a blocked change costs no draft calls.
            touched = [d.article_id for d in answer.decisions if d.action != "none"]
            with connect(database_url) as conn:
                if blockers := blocking_proposals(conn, change_id, touched):
                    raise ChangeBlocked(blockers)
            proposals = draft_proposals(model, change, candidates, answer, existing, today, lessons)
        with connect(database_url) as conn:
            save_proposals(conn, change_id, proposals)
        log.info("Processed %s: %d proposal(s).", change_id, len(proposals))
        return True
    except ChangeBlocked as blocked:
        log.info("%s is blocked by pending proposals %s.", change_id, blocked.proposal_ids)
        mark_blocked(database_url, change_id, blocked.proposal_ids)
        return False
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}" if isinstance(exc, SAFE_TO_LOG) else type(exc).__name__
        log.warning("Processing %s failed (%s).", change_id, detail)
        mark_failed(database_url, change_id)
        return False


def draft_proposals(
    model: ModelClient,
    change: ProductChange,
    candidates: list[Candidate],
    answer: DecideAnswer,
    existing: list[tuple[str, str, str]],
    today: date,
    lessons: str = "",
) -> list[Proposal]:
    """Draft a proposal for each article the decision says to change, and a new article if needed."""
    by_id = {c.article_id: c for c in candidates}
    proposals: list[Proposal] = []
    for decision in answer.decisions:
        article = by_id[decision.article_id]
        if decision.action == "update":
            # The draft sees what the decide step found (T-3 step 5).
            draft = draft_update(model, change, article, today, decision, lessons=lessons)
            proposals.append(
                Proposal("update", article.article_id, article.version, draft.reason, edits=[e.model_dump() for e in draft.edits])
            )
        elif decision.action == "archive":
            # No draft call: nothing is written, the decide step's reason is the proposal's reason (T-3 step 5).
            proposals.append(Proposal("archive", article.article_id, article.version, decision.reason))
        # 'none': no proposal (Prop-3).
    if answer.needs_new_article:
        new = draft_new_article(model, change, existing, answer.new_article_reason, today, lessons=lessons)
        proposals.append(
            Proposal(
                "new",
                None,
                None,
                new.reason,
                new_article=new.model_dump(include={"title", "category", "tags", "body"}),
                open_questions=new.open_questions,
            )
        )
    return proposals


def save_proposals(conn: psycopg.Connection[DictRow], change_id: str, proposals: list[Proposal]) -> None:
    """All proposals and the 'processed' status in one transaction (T-3 step 7).

    Raises ChangeBlocked, saving nothing, if a pending proposal appeared on one of the
    articles while the model was drafting. Raises StaleArticle, saving nothing, if a manual
    edit or archive happened meanwhile: the drafts were written against the old text.
    """
    touched = sorted({p.article_id for p in proposals if p.article_id is not None})
    with conn.transaction():
        # Lock the articles first: another change, edit or archive on the same article waits
        # here, and the checks below see what it wrote.
        locked = conn.execute(
            "SELECT id, live_version, archived FROM articles WHERE id = ANY(%s) ORDER BY id FOR UPDATE", (touched,)
        ).fetchall()
        if blockers := blocking_proposals(conn, change_id, touched):
            raise ChangeBlocked(blockers)
        drafted_on = {p.article_id: p.base_version for p in proposals if p.article_id is not None}
        if any(row["archived"] or row["live_version"] != drafted_on[row["id"]] for row in locked):
            raise StaleArticle()
        for p in proposals:
            conn.execute(
                """
                INSERT INTO proposals (change_id, article_id, kind, base_version, edits, new_article, open_questions, reason)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    change_id,
                    p.article_id,
                    p.kind,
                    p.base_version,
                    Jsonb(p.edits) if p.edits is not None else None,
                    Jsonb(p.new_article) if p.new_article is not None else None,
                    p.open_questions,
                    p.reason,
                ),
            )
        row = conn.execute(
            """
            UPDATE changes SET status = 'processed', processed_at = now(), error_summary = NULL
            WHERE id = %s AND status = 'processing'
            RETURNING id
            """,
            (change_id,),
        ).fetchone()
        if row is None:
            # Raising inside the transaction undoes the inserts above.
            raise RuntimeError("change is no longer processing")


def blocking_proposals(conn: psycopg.Connection[DictRow], change_id: str, article_ids: list[str]) -> list[int]:
    """IDs of pending proposals from other changes on these articles (M-26)."""
    rows = conn.execute(
        "SELECT id FROM proposals WHERE status = 'pending' AND article_id = ANY(%s) AND change_id <> %s ORDER BY id",
        (article_ids, change_id),
    ).fetchall()
    return [row["id"] for row in rows]


def mark_blocked(database_url: str | None, change_id: str, proposal_ids: list[int]) -> None:
    with connect(database_url) as conn, conn.transaction():
        conn.execute(
            "UPDATE changes SET status = 'blocked', blocked_by = %s, error_summary = NULL WHERE id = %s",
            (proposal_ids, change_id),
        )


def mark_failed(database_url: str | None, change_id: str) -> None:
    with connect(database_url) as conn, conn.transaction():
        conn.execute(
            "UPDATE changes SET status = 'failed', error_summary = %s WHERE id = %s",
            (FAILED_SUMMARY, change_id),
        )


def fail_interrupted_changes(database_url: str | None) -> int:
    """On startup, before anything is claimed: a change left in 'processing' by a stopped app becomes 'failed'."""
    with connect(database_url) as conn, conn.transaction():
        cursor = conn.execute(
            "UPDATE changes SET status = 'failed', error_summary = %s WHERE status = 'processing'", (FAILED_SUMMARY,)
        )
        return cursor.rowcount


def claim_for_retry(database_url: str | None, change_id: str) -> bool:
    """Set a failed or blocked change back to 'processing' in one statement.

    A blocked change is claimed only once none of its blockers is pending. Separate from
    processing, so the request answers at once and the processing runs in the background.
    """
    with connect(database_url) as conn, conn.transaction():
        row = conn.execute(
            """
            UPDATE changes SET status = 'processing', error_summary = NULL, blocked_by = NULL
            WHERE id = %s
              AND (status = 'failed'
                   OR (status = 'blocked' AND NOT EXISTS (
                       SELECT 1 FROM proposals WHERE id = ANY(changes.blocked_by) AND status = 'pending')))
            RETURNING id
            """,
            (change_id,),
        ).fetchone()
    return row is not None


def mark_not_relevant(database_url: str | None, change_id: str, who: str, reason: str | None = None) -> bool:
    """Close a blocked or failed change without processing it (M-29). No model call. Returns True if closed."""
    with connect(database_url) as conn, conn.transaction():
        row = conn.execute(
            """
            UPDATE changes SET status = 'not_relevant', closed_by = %s, closed_at = now(), closed_reason = %s,
                blocked_by = NULL, error_summary = NULL
            WHERE id = %s AND status IN ('blocked', 'failed')
            RETURNING id
            """,
            (who, reason, change_id),
        ).fetchone()
    return row is not None


def process_received_changes(database_url: str | None, embedder: Embedder, model: ModelClient) -> list[str]:
    """Claim and process every change waiting in 'received', oldest first. Returns the IDs processed.

    Covers both the channel and the manual form: both only record a change, and this picks it up.
    """
    with connect(database_url) as conn:
        ids = [row["id"] for row in conn.execute("SELECT id FROM changes WHERE status = 'received' ORDER BY published_at")]
    done: list[str] = []
    for change_id in ids:
        with connect(database_url) as conn:
            if not claim_change(conn, change_id):
                continue  # another run claimed it first (M-3)
        if process_change(database_url, embedder, model, change_id):
            done.append(change_id)
    return done


def load_change(conn: psycopg.Connection[DictRow], change_id: str) -> ProductChange:
    row = conn.execute(
        "SELECT id, source, published_at, title, change_type, plans_affected, description FROM changes WHERE id = %s",
        (change_id,),
    ).fetchone()
    if row is None:
        raise LookupError(change_id)
    return ProductChange.model_validate(row)
