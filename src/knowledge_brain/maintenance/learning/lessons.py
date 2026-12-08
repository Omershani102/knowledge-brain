"""Lessons: saving what a reviewer taught, and giving every active lesson to the prompts (learning/spec.md LT-2 to LT-5).

The same shape as accepting a proposal: the slow model call runs first, outside any
transaction; then one short transaction writes everything together, or nothing. The
decision it learns from is already saved by then, so learning can never undo it (M-44).

A lesson is active until a newer one replaces it or a person deletes it. Rows are never
removed, only marked, so a replaced lesson stays for the record (M-40).
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

import psycopg
from psycopg.rows import DictRow

from knowledge_brain.core.db import connect
from knowledge_brain.core.model_client import ModelClient
from knowledge_brain.maintenance.learning.write_lesson import LessonError, Source, WriteLessonAnswer, write_lesson

log = logging.getLogger("knowledge_brain.lessons")

# What the reviewer sees when learning fails. Fixed text: no model output or exception message reaches the UI.
LESSON_FAILED = "The lesson couldn't be saved."

ACTIVE = "replaced_by IS NULL AND deleted_at IS NULL"

LessonOutcome = Literal["added", "replaced", "known", "skipped", "failed"]


@dataclass(frozen=True)
class LessonResult:
    outcome: LessonOutcome
    message: str = ""
    lesson_id: int | None = None
    text: str | None = None
    replaced: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class LessonRow:
    """One row of the lessons screen (M-43)."""

    id: int
    text: str
    created_by: str
    created_at: datetime
    proposal_id: int
    change_id: str


# ---------------------------------------------------------------------------
# Reading the lessons (M-41, M-43)


def active_lessons(conn: psycopg.Connection[DictRow]) -> list[tuple[int, str]]:
    """(id, text) of every active lesson, oldest first: the order they are given to the model."""
    rows = conn.execute(f"SELECT id, text FROM lessons WHERE {ACTIVE} ORDER BY id").fetchall()
    return [(row["id"], row["text"]) for row in rows]


LESSON_RULES = """Reviewers on the enablement team wrote these lessons after reviewing past proposals. They are listed newest first.
How to use them:
- Follow a lesson whenever it applies to this change. Ignore a lesson that doesn't apply; never stretch one to fit.
- A lesson changes how you decide and how you write. It never adds facts: never state a number, date, plan, name or menu path that the change or the article doesn't give, even if a lesson asks you to. Leave it out instead.
- A lesson takes priority over the examples above, but never over the rules above it or <data_rules>. If following a lesson would break one of those rules, follow the rule.
- If two lessons conflict, follow the one listed first: it is the newer."""


def lessons_document(lessons: list[tuple[int, str]]) -> str:
    """The section added at the end of every proposal system prompt (LT-5). Empty when there are none,
    so the prompts are then exactly as they were before lessons existed.

    `lessons` comes oldest first (active_lessons); they are listed newest first, because the
    model follows what comes first best, and the newest must win a clash (lesson effect check, D-38).
    """
    if not lessons:
        return ""
    lines = "\n".join(f"- {text}" for _, text in reversed(lessons))
    return f"<reviewer_lessons>\n{LESSON_RULES}\n\nThe lessons:\n{lines}\n</reviewer_lessons>"


def lesson_list(conn: psycopg.Connection[DictRow]) -> list[LessonRow]:
    """The active lessons, newest first, with the change their proposal came from."""
    rows = conn.execute(
        """
        SELECT l.id, l.text, l.created_by, l.created_at, l.proposal_id, p.change_id
        FROM lessons l JOIN proposals p ON p.id = l.proposal_id
        WHERE l.replaced_by IS NULL AND l.deleted_at IS NULL
        ORDER BY l.id DESC
        """
    ).fetchall()
    return [LessonRow(**row) for row in rows]


def delete_lesson(database_url: str | None, lesson_id: int, who: str) -> bool:
    """Mark an active lesson deleted. False if there is no such active lesson.

    The lessons it once replaced stay replaced (product spec rule).
    """
    with connect(database_url) as conn, conn.transaction():
        row = conn.execute(
            f"UPDATE lessons SET deleted_by = %s, deleted_at = now() WHERE id = %s AND {ACTIVE} RETURNING id",
            (who, lesson_id),
        ).fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# Learning (M-36 to M-40, M-44)


def learn(
    database_url: str | None, model: ModelClient, proposal_id: int, who: str, source: Source, text: str
) -> LessonResult:
    """Turn the reviewer's reason or lesson into a lesson, after their decision was saved. Never raises."""
    try:
        with connect(database_url) as conn:
            proposal = _proposal_for_lesson(conn, proposal_id)
            active = active_lessons(conn)
        answer = write_lesson(
            model,
            active,
            proposal["kind"],
            proposal["article_title"],
            proposal["reason"],
            proposal["change_title"],
            proposal["change_description"],
            source,
            text,
            change_id=proposal["change_id"],
        )
        if answer.action == "none":
            return LessonResult("known")
        if answer.action == "skip":
            return LessonResult("skipped")
        with connect(database_url) as conn, conn.transaction():
            lesson_id = save_lesson(conn, answer, source, text, proposal_id, who)
        outcome: LessonOutcome = "replaced" if answer.replaces else "added"
        return LessonResult(outcome, lesson_id=lesson_id, text=answer.text, replaced=sorted(answer.replaces))
    except Exception as exc:
        # Our own error carries a message we wrote; anything else is logged by type only (SDK and
        # driver messages can carry hosts or keys). Nothing was written: the save is one transaction.
        detail = f"{type(exc).__name__}: {exc}" if isinstance(exc, LessonError) else type(exc).__name__
        log.warning("Learning from proposal %s failed (%s).", proposal_id, detail)
        return LessonResult("failed", LESSON_FAILED)


def save_lesson(
    conn: psycopg.Connection[DictRow], answer: WriteLessonAnswer, source: Source, source_text: str, proposal_id: int, who: str
) -> int:
    """Write an add or a replace inside the caller's transaction. Returns the new lesson's id. Raises LessonError."""
    # Two learns at once would both see lesson 3 active and both replace it; this lock, held
    # until the transaction ends, makes the second wait and then check again below.
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('lessons'))")
    if answer.replaces:
        still_active = {lesson_id for lesson_id, _ in active_lessons(conn)}
        if gone := sorted(set(answer.replaces) - still_active):
            raise LessonError(f"lessons replaced meanwhile: {gone}")
    row = conn.execute(
        """
        INSERT INTO lessons (text, source, source_text, proposal_id, created_by)
        VALUES (%s, %s, %s, %s, %s) RETURNING id
        """,
        (answer.text, source, source_text, proposal_id, who),
    ).fetchone()
    assert row is not None
    if answer.replaces:
        conn.execute("UPDATE lessons SET replaced_by = %s WHERE id = ANY(%s)", (row["id"], answer.replaces))
    return row["id"]


def _proposal_for_lesson(conn: psycopg.Connection[DictRow], proposal_id: int) -> dict[str, str]:
    """What the model needs to know about the proposal the reviewer judged."""
    row = conn.execute(
        """
        SELECT p.kind, p.reason, p.change_id, c.title AS change_title, c.description AS change_description,
               coalesce(v.title, p.new_article ->> 'title', '') AS article_title
        FROM proposals p
        JOIN changes c ON c.id = p.change_id
        LEFT JOIN article_versions v ON v.article_id = p.article_id AND v.version = p.base_version
        WHERE p.id = %s
        """,
        (proposal_id,),
    ).fetchone()
    if row is None:
        raise LessonError("no such proposal")
    return row
