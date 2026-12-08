"""Review and manual changes: the only ways content goes live (src/knowledge_brain/maintenance/spec.md T-5).

Accept, reject, manual edit and manual archive. Each is a plain function the reviewer UI
will call later (stage 4 builds them without endpoints, D-26).

The same shape as processing a change: the slow network call (the embedding of the new
text) runs first, outside any transaction; then one short transaction locks the article
row, checks the version, and writes everything together (M-13). If the embedding fails,
nothing is written and the result says "retry".
"""

import logging
from dataclasses import asdict, dataclass
from typing import Any, Literal, get_args

import psycopg
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from knowledge_brain.core.db import connect
from knowledge_brain.core.embedder import Embedder
from knowledge_brain.maintenance.draft import Category, Edit, apply_edits
from knowledge_brain.maintenance.load_articles import text_to_embed

log = logging.getLogger("knowledge_brain.review")

Outcome = Literal["accepted", "rejected", "saved", "archived", "outdated", "refused", "failed"]

# What the reviewer sees. Fixed texts: no exception message or secret reaches the UI.
ACCEPT_FAILED = "Accept failed. Retry."
SAVE_FAILED = "Save failed. Retry."
OUTDATED = "The article changed after this proposal was drafted, so it can't be accepted as is."
ALREADY_DECIDED = "This proposal was already accepted or rejected."
NOT_FOUND = "Not found."
LOCKED = "This article has a pending proposal. Accept or reject it first."
ARCHIVED = "This article is archived."
INVALID_CONTENT = "Title and body can't be empty, and the category must be one of the five."
BAD_RESTORE = "Only an earlier version of this article can be restored."


@dataclass(frozen=True)
class Result:
    outcome: Outcome
    message: str = ""
    article_id: str | None = None
    version: int | None = None  # the new live version, when one was written
    blocking_proposal: int | None = None  # the pending proposal that locks the article (M-24)


@dataclass(frozen=True)
class Content:
    """An article's content as one version holds it. Also what a person sends from the editor (U-10)."""

    title: str
    category: str
    tags: list[str]
    body: str

    def is_valid(self) -> bool:
        # The endpoint checks this first (422); checked here too, so no caller can store
        # an article the library and the model prompts can't place.
        return bool(self.title.strip()) and bool(self.body.strip()) and self.category in get_args(Category)


# ---------------------------------------------------------------------------
# Accept and reject (M-12, M-13, M-14)


def accept_proposal(
    database_url: str | None,
    embedder: Embedder,
    proposal_id: int,
    who: str,
    edited: Content | None = None,
) -> Result:
    """Accept a pending proposal, or edit-then-accept it with `edited` (all four fields, U-10).

    Update: a new version from the edits (or the edited body) goes live. New: the next free
    ID (kb-031, ...) at version 1. Archive: the article is hidden. If the article changed
    or was archived since the proposal was drafted, the proposal becomes 'outdated' and
    nothing is written (M-14).
    """
    if edited is not None and not edited.is_valid():
        return Result("refused", INVALID_CONTENT)
    with connect(database_url) as conn:
        proposal = conn.execute("SELECT * FROM proposals WHERE id = %s", (proposal_id,)).fetchone()
        if proposal is None:
            return Result("refused", NOT_FOUND)
        if proposal["status"] != "pending":
            return Result("refused", ALREADY_DECIDED)
        content = None if proposal["kind"] == "archive" else _accepted_content(conn, proposal, edited)

    vector = None
    if content is not None:
        try:
            vector = embedder.embed([text_to_embed(content.title, content.body)], "document", step="accept")[0]
        except Exception as exc:
            # Logged by type only: SDK messages can carry URLs or keys. The proposal stays pending (Rev-12).
            log.warning("Accepting proposal %s failed (%s).", proposal_id, type(exc).__name__)
            return Result("failed", ACCEPT_FAILED)

    # The reviewer's version is kept beside the proposal's own text, so learning can compare them (M-30).
    final = Jsonb(asdict(edited)) if edited is not None else None
    with connect(database_url) as conn, conn.transaction():
        # Lock the proposal: two accepts of the same proposal can't both pass the check below.
        row = conn.execute("SELECT status FROM proposals WHERE id = %s FOR UPDATE", (proposal_id,)).fetchone()
        if row is None or row["status"] != "pending":
            return Result("refused", ALREADY_DECIDED)

        if proposal["kind"] == "new":
            assert content is not None and vector is not None
            article_id = _next_article_id(conn)
            conn.execute("INSERT INTO articles (id, live_version) VALUES (%s, 1)", (article_id,))
            _insert_version(conn, article_id, 1, content, vector, who, "proposal", proposal_id)
            _mark_accepted(conn, proposal_id, who, final, article_id)
            return Result("accepted", article_id=article_id, version=1)

        article_id = proposal["article_id"]
        # The article row lock: a second accept on the same article waits here, then sees
        # the new live_version and becomes outdated (Rev-10).
        article = conn.execute(
            "SELECT live_version, archived FROM articles WHERE id = %s FOR UPDATE", (article_id,)
        ).fetchone()
        assert article is not None
        if article["archived"] or article["live_version"] != proposal["base_version"]:
            conn.execute("UPDATE proposals SET status = 'outdated' WHERE id = %s", (proposal_id,))
            return Result("outdated", OUTDATED, article_id=article_id)

        if proposal["kind"] == "archive":
            _archive(conn, article_id, who)
            _mark_accepted(conn, proposal_id, who, final, None)
            return Result("accepted", article_id=article_id, version=article["live_version"])

        assert content is not None and vector is not None
        version = article["live_version"] + 1
        _insert_version(conn, article_id, version, content, vector, who, "proposal", proposal_id)
        conn.execute("UPDATE articles SET live_version = %s WHERE id = %s", (version, article_id))
        _mark_accepted(conn, proposal_id, who, final, None)
        return Result("accepted", article_id=article_id, version=version)


def reject_proposal(database_url: str | None, proposal_id: int, who: str, reason: str | None = None) -> Result:
    """Reject a pending proposal, with an optional reason. The article doesn't change."""
    with connect(database_url) as conn, conn.transaction():
        row = conn.execute(
            """
            UPDATE proposals SET status = 'rejected', decided_by = %s, decided_at = now(), decision_reason = %s
            WHERE id = %s AND status = 'pending'
            RETURNING article_id
            """,
            (who, reason, proposal_id),
        ).fetchone()
    if row is None:
        return Result("refused", ALREADY_DECIDED)
    return Result("rejected", article_id=row["article_id"])


def _accepted_content(conn: psycopg.Connection[DictRow], proposal: dict[str, Any], edited: Content | None) -> Content:
    """The article as it will go live: the reviewer's version if they edited, else the proposal's."""
    if edited is not None:
        return edited
    if proposal["kind"] == "new":
        new = proposal["new_article"]
        return Content(new["title"], new["category"], new["tags"], new["body"])
    base = conn.execute(
        "SELECT title, category, tags, body FROM article_versions WHERE article_id = %s AND version = %s",
        (proposal["article_id"], proposal["base_version"]),
    ).fetchone()
    assert base is not None
    # If the article has moved on, these edits may no longer apply; the version check in the
    # transaction marks the proposal outdated, so the body built here is never written.
    body = apply_edits(base["body"], [Edit(**e) for e in proposal["edits"]])
    return Content(base["title"], base["category"], base["tags"], body)


def _mark_accepted(
    conn: psycopg.Connection[DictRow], proposal_id: int, who: str, final: Jsonb | None, new_article_id: str | None
) -> None:
    conn.execute(
        """
        UPDATE proposals SET status = 'accepted', decided_by = %s, decided_at = now(), final_article = %s,
            article_id = coalesce(article_id, %s)
        WHERE id = %s
        """,
        (who, final, new_article_id, proposal_id),
    )


def _next_article_id(conn: psycopg.Connection[DictRow]) -> str:
    """kb-031, kb-032, ...: one more than the highest number used so far."""
    # Two new-article accepts at once would compute the same ID; this lock, held until the
    # transaction ends, makes the second wait and then see the first one's article.
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('next_article_id'))")
    row = conn.execute("SELECT max(substring(id FROM '[0-9]+$')::int) AS n FROM articles").fetchone()
    number = (row["n"] if row and row["n"] is not None else 0) + 1
    return f"kb-{number:03d}"


# ---------------------------------------------------------------------------
# Manual edit and archive (M-15, M-16, M-24)


def edit_article(
    database_url: str | None,
    embedder: Embedder,
    article_id: str,
    who: str,
    content: Content,
    restored_from: int | None = None,
) -> Result:
    """Save a manual edit of all four fields as a new live version (U-10). Refused while the article has a pending proposal.

    `restored_from` marks the edit as a restore of that earlier version (M-18). The content still comes
    from the editor: the person saw the old version there and may have changed it before saving."""
    if not content.is_valid():
        return Result("refused", INVALID_CONTENT, article_id=article_id)
    with connect(database_url) as conn:
        current = _live(conn, article_id)
        if current is None:
            return Result("refused", NOT_FOUND)
        if refusal := _refusal(conn, article_id):
            return refusal  # checked before the embedding too, so a refused edit costs nothing
        if restored_from is not None and not _is_earlier_version(conn, article_id, restored_from):
            return Result("refused", BAD_RESTORE, article_id=article_id)
    try:
        vector = embedder.embed([text_to_embed(content.title, content.body)], "document", step="manual_edit")[0]
    except Exception as exc:
        log.warning("Manual edit of %s failed (%s).", article_id, type(exc).__name__)
        return Result("failed", SAVE_FAILED)

    with connect(database_url) as conn, conn.transaction():
        article = conn.execute("SELECT live_version FROM articles WHERE id = %s FOR UPDATE", (article_id,)).fetchone()
        assert article is not None
        # Again under the lock: a proposal may have been saved while the embedding ran.
        if refusal := _refusal(conn, article_id):
            return refusal
        if restored_from is not None and not _is_earlier_version(conn, article_id, restored_from):
            return Result("refused", BAD_RESTORE, article_id=article_id)
        version = article["live_version"] + 1
        _insert_version(conn, article_id, version, content, vector, who, "manual", None, restored_from)
        conn.execute("UPDATE articles SET live_version = %s WHERE id = %s", (version, article_id))
    return Result("saved", article_id=article_id, version=version)


def archive_article(database_url: str | None, article_id: str, who: str) -> Result:
    """Archive by hand. Refused while the article has a pending proposal."""
    with connect(database_url) as conn, conn.transaction():
        article = conn.execute("SELECT live_version FROM articles WHERE id = %s FOR UPDATE", (article_id,)).fetchone()
        if article is None:
            return Result("refused", NOT_FOUND)
        if refusal := _refusal(conn, article_id):
            return refusal
        _archive(conn, article_id, who)
    return Result("archived", article_id=article_id, version=article["live_version"])


def _refusal(conn: psycopg.Connection[DictRow], article_id: str) -> Result | None:
    """Why a manual change can't go ahead: the article is archived or locked by a pending proposal (M-24)."""
    archived = conn.execute("SELECT archived FROM articles WHERE id = %s", (article_id,)).fetchone()
    if archived is not None and archived["archived"]:
        return Result("refused", ARCHIVED, article_id=article_id)
    pending = conn.execute(
        "SELECT id FROM proposals WHERE article_id = %s AND status = 'pending' ORDER BY id LIMIT 1", (article_id,)
    ).fetchone()
    if pending is not None:
        return Result("refused", LOCKED, article_id=article_id, blocking_proposal=pending["id"])
    return None


def _is_earlier_version(conn: psycopg.Connection[DictRow], article_id: str, version: int) -> bool:
    """A version of this article that exists and isn't the live one: the only thing a restore can bring back."""
    row = conn.execute(
        """
        SELECT 1 FROM article_versions v JOIN articles a ON a.id = v.article_id
        WHERE v.article_id = %s AND v.version = %s AND v.version <> a.live_version
        """,
        (article_id, version),
    ).fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# Shared writes


def _live(conn: psycopg.Connection[DictRow], article_id: str) -> dict[str, Any] | None:
    return conn.execute(
        """
        SELECT v.title, v.category, v.tags, v.body FROM articles a
        JOIN article_versions v ON v.article_id = a.id AND v.version = a.live_version
        WHERE a.id = %s
        """,
        (article_id,),
    ).fetchone()


def _insert_version(
    conn: psycopg.Connection[DictRow],
    article_id: str,
    version: int,
    content: Content,
    vector: list[float],
    who: str,
    source: str,
    proposal_id: int | None,
    restored_from: int | None = None,
) -> None:
    """A new row; versions are only ever inserted (M-17). search_text is computed by Postgres from the row."""
    conn.execute(
        """
        INSERT INTO article_versions
            (article_id, version, title, category, tags, body, embedding, created_by, source, proposal_id, restored_from)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (article_id, version, content.title, content.category, content.tags, content.body, vector, who, source, proposal_id, restored_from),
    )


def _archive(conn: psycopg.Connection[DictRow], article_id: str, who: str) -> None:
    conn.execute(
        "UPDATE articles SET archived = true, archived_at = now(), archived_by = %s WHERE id = %s", (who, article_id)
    )
