"""What the screens read (app/spec.md UT-1): the queue, a change page, the library, an article page, and the diff.

Reads only. Kept apart from core/live_articles.py, which sees live articles only, because these
screens also show archived articles, proposals and versions. The data comes back ready to show.
"""

import difflib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

import psycopg
from psycopg.rows import DictRow

from knowledge_brain.maintenance.articles import Content
from knowledge_brain.maintenance.review import pending_proposal, proposed_content

# ---------------------------------------------------------------------------
# Blocked changes (M-26, M-28)


@dataclass(frozen=True)
class Blocker:
    proposal_id: int
    article_id: str | None
    change_id: str
    status: str  # 'pending' while it still blocks


@dataclass(frozen=True)
class BlockedChange:
    change_id: str
    title: str
    blockers: list[Blocker]

    @property
    def ready(self) -> bool:
        """No blocker is still pending: show "no longer blocked", with Retry or Not relevant (M-28)."""
        return all(b.status != "pending" for b in self.blockers)


def blocked_changes(conn: psycopg.Connection[DictRow], change_id: str | None = None) -> list[BlockedChange]:
    """Every blocked change (or only `change_id`) and what blocks it, oldest first (M-28)."""
    changes = conn.execute(
        "SELECT id, title, blocked_by FROM changes WHERE status = 'blocked' AND (%(id)s::text IS NULL OR id = %(id)s)"
        " ORDER BY published_at",
        {"id": change_id},
    ).fetchall()
    result: list[BlockedChange] = []
    for change in changes:
        rows = conn.execute(
            "SELECT id, article_id, change_id, status FROM proposals WHERE id = ANY(%s) ORDER BY id",
            (change["blocked_by"] or [],),
        ).fetchall()
        blockers = [Blocker(r["id"], r["article_id"], r["change_id"], r["status"]) for r in rows]
        result.append(BlockedChange(change["id"], change["title"], blockers))
    return result


def blocked_change(conn: psycopg.Connection[DictRow], change_id: str) -> BlockedChange | None:
    """The change and what blocks it, or None if it isn't blocked."""
    return next(iter(blocked_changes(conn, change_id)), None)


def changes_waiting_for(conn: psycopg.Connection[DictRow], proposal_id: int) -> list[str]:
    """The blocked changes this proposal blocks, so its screen can say "1 change waits for this" (M-28)."""
    rows = conn.execute(
        "SELECT id FROM changes WHERE status = 'blocked' AND %s = ANY(blocked_by) ORDER BY published_at",
        (proposal_id,),
    ).fetchall()
    return [row["id"] for row in rows]


# ---------------------------------------------------------------------------
# The diff (U-6, UT-5)

LineKind = Literal["same", "removed", "added"]


@dataclass(frozen=True)
class Segment:
    text: str
    changed: bool  # inside a removed or added line: this piece is what changed


@dataclass(frozen=True)
class DiffLine:
    kind: LineKind
    segments: list[Segment]


def diff_lines(before: str, after: str) -> list[DiffLine]:
    """The change from `before` to `after`, line by line, as on GitHub (UT-5).

    Each line of the full article comes back once, or twice when it changed: first as removed,
    then as added. Joining the 'same' and 'removed' lines with "\n" gives `before` exactly;
    'same' and 'added' give `after` (test UI-3).
    """
    old, new = before.split("\n"), after.split("\n")
    lines: list[DiffLine] = []
    # autojunk=False: the heuristic that skips frequent items would treat blank lines and
    # spaces as junk and align worse; the articles are short, so the full match is cheap.
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if op == "equal":
            lines += [DiffLine("same", [Segment(text, False)]) for text in old[i1:i2]]
        elif op == "delete":
            lines += [DiffLine("removed", [Segment(text, False)]) for text in old[i1:i2]]
        elif op == "insert":
            lines += [DiffLine("added", [Segment(text, False)]) for text in new[j1:j2]]
        else:  # 'replace': show which words changed inside these lines
            removed, added = _changed_words("\n".join(old[i1:i2]), "\n".join(new[j1:j2]))
            lines += [DiffLine("removed", segments) for segments in removed]
            lines += [DiffLine("added", segments) for segments in added]
    return lines


def _changed_words(before: str, after: str) -> tuple[list[list[Segment]], list[list[Segment]]]:
    """Compare two blocks of lines word by word; return each block's lines with the changed pieces flagged."""
    old, new = _tokens(before), _tokens(after)
    old_changed, new_changed = [False] * len(old), [False] * len(new)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if op != "equal":
            old_changed[i1:i2] = [True] * (i2 - i1)
            new_changed[j1:j2] = [True] * (j2 - j1)
    return _split_lines(old, old_changed), _split_lines(new, new_changed)


def _tokens(text: str) -> list[str]:
    # Words, punctuation marks and spaces are separate tokens, so "time" -> "time." flags only
    # the "."; a line break is its own token so the block can be cut back into lines.
    return re.findall(r"\n|[^\S\n]+|\w+|[^\w\s]", text)


def _split_lines(tokens: list[str], changed: list[bool]) -> list[list[Segment]]:
    lines: list[list[Segment]] = [[]]
    for token, is_changed in zip(tokens, changed, strict=True):
        if token == "\n":
            lines.append([])
        elif lines[-1] and lines[-1][-1].changed == is_changed:
            # Joined to the previous piece when both are changed or both are not: fewer, longer pieces.
            lines[-1][-1] = Segment(lines[-1][-1].text + token, is_changed)
        else:
            lines[-1].append(Segment(token, is_changed))
    return [line or [Segment("", False)] for line in lines]


# ---------------------------------------------------------------------------
# The queue (U-3)

QueueGroup = Literal["attention", "processing", "review"]
GROUP_ORDER: dict[QueueGroup, int] = {"attention": 0, "processing": 1, "review": 2}


@dataclass(frozen=True)
class QueueChange:
    id: str
    title: str
    source: str
    status: str
    group: QueueGroup
    pending_count: int
    waits_for: list[Blocker]  # a blocked change: the proposals it waits for (M-28)
    ready: bool  # a blocked change whose blockers are all decided: Retry or Not relevant


@dataclass(frozen=True)
class Queue:
    pending_total: int
    changes: list[QueueChange]


def queue(conn: psycopg.Connection[DictRow]) -> Queue:
    """The changes that need attention, in the order of U-3."""
    rows = conn.execute(
        """
        SELECT c.id, c.title, c.source, c.status, c.published_at,
               count(p.id) FILTER (WHERE p.status = 'pending') AS pending_count
        FROM changes c LEFT JOIN proposals p ON p.change_id = c.id
        GROUP BY c.id
        ORDER BY c.published_at, c.id
        """
    ).fetchall()
    blocked = {b.change_id: b for b in blocked_changes(conn)}

    changes: list[QueueChange] = []
    for row in rows:
        group = _group(row["status"], row["pending_count"])
        if group is None:
            continue  # processed with nothing pending, or Not relevant: it has left the queue
        b = blocked.get(row["id"])
        changes.append(
            QueueChange(
                row["id"], row["title"], row["source"], row["status"], group, row["pending_count"],
                b.blockers if b else [], b.ready if b else False,
            )
        )
    # A stable sort keeps the date order within a group.
    changes = sorted(changes, key=lambda c: GROUP_ORDER[c.group])
    return Queue(sum(c.pending_count for c in changes), changes)


def _group(status: str, pending_count: int) -> QueueGroup | None:
    if status in ("blocked", "failed"):
        return "attention"
    if status in ("received", "processing"):
        return "processing"
    if status == "processed" and pending_count > 0:
        return "review"
    return None


# ---------------------------------------------------------------------------
# The history: changes that have left the queue (U-22)


@dataclass(frozen=True)
class HistoryRow:
    id: str
    title: str
    source: str  # channel, manual
    status: str  # processed, not_relevant
    finished_at: datetime | None
    accepted: int
    edited: int  # of the accepted, how many the reviewer edited first
    rejected: int
    outdated: int
    closed_by: str | None
    closed_reason: str | None


def history(conn: psycopg.Connection[DictRow]) -> list[HistoryRow]:
    """Every change that has left the queue, newest first by when it finished."""
    rows = conn.execute(
        """
        SELECT c.id, c.title, c.source, c.status, c.closed_by, c.closed_reason,
               count(p.id) FILTER (WHERE p.status = 'pending') AS pending_count,
               count(p.id) FILTER (WHERE p.status = 'accepted') AS accepted,
               count(p.id) FILTER (WHERE p.status = 'accepted' AND p.final_article IS NOT NULL) AS edited,
               count(p.id) FILTER (WHERE p.status = 'rejected') AS rejected,
               count(p.id) FILTER (WHERE p.status = 'outdated') AS outdated,
               -- greatest() skips NULLs: a change with no proposals has only processed_at,
               -- and an outdated proposal has no decided_at.
               CASE WHEN c.status = 'not_relevant' THEN c.closed_at
                    ELSE greatest(c.processed_at, max(p.decided_at)) END AS finished_at
        FROM changes c LEFT JOIN proposals p ON p.change_id = c.id
        GROUP BY c.id
        """
    ).fetchall()
    finished = [
        HistoryRow(
            r["id"], r["title"], r["source"], r["status"], r["finished_at"], r["accepted"], r["edited"],
            r["rejected"], r["outdated"], r["closed_by"], r["closed_reason"],
        )
        for r in rows
        # The queue's own rule, so a change is in exactly one of the two screens.
        if _group(r["status"], r["pending_count"]) is None
    ]
    return sorted(finished, key=lambda h: (h.finished_at or datetime.min.replace(tzinfo=UTC), h.id), reverse=True)


# ---------------------------------------------------------------------------
# A change and its proposals (U-5 to U-8)


@dataclass(frozen=True)
class ProposalView:
    id: int
    kind: str  # update, archive, new
    status: str  # pending, accepted, rejected, outdated
    article_id: str | None
    article_title: str | None
    reason: str
    open_questions: list[str]
    outdated: bool  # can't be accepted as is (M-14); shown before anyone clicks
    waiting_changes: list[str]  # blocked changes that wait for this proposal (M-28)
    diff: list[DiffLine]  # pending updates only
    result: Content | None  # the article as it would go live; fills the editor. None for an archive
    decided_by: str | None
    decided_at: datetime | None
    decision_reason: str | None


@dataclass(frozen=True)
class ChangePage:
    id: str
    source: str
    published_at: datetime
    title: str
    change_type: str
    plans_affected: list[str]
    description: str
    status: str
    error_summary: str | None
    waits_for: list[Blocker]
    ready: bool
    closed_by: str | None
    closed_reason: str | None
    proposals: list[ProposalView]


def change_status(conn: psycopg.Connection[DictRow], change_id: str) -> str | None:
    """A change's status, or None if there is no such change. To explain a refused retry or Not relevant."""
    row = conn.execute("SELECT status FROM changes WHERE id = %s", (change_id,)).fetchone()
    return row["status"] if row else None


def change_page(conn: psycopg.Connection[DictRow], change_id: str) -> ChangePage | None:
    change = conn.execute("SELECT * FROM changes WHERE id = %s", (change_id,)).fetchone()
    if change is None:
        return None
    blocked = blocked_change(conn, change_id)
    rows = conn.execute(
        """
        SELECT p.*, a.live_version, a.archived, v.title AS live_title
        FROM proposals p
        LEFT JOIN articles a ON a.id = p.article_id
        LEFT JOIN article_versions v ON v.article_id = a.id AND v.version = a.live_version
        WHERE p.change_id = %s
        ORDER BY p.id
        """,
        (change_id,),
    ).fetchall()
    return ChangePage(
        change["id"], change["source"], change["published_at"], change["title"], change["change_type"],
        change["plans_affected"], change["description"], change["status"], change["error_summary"],
        blocked.blockers if blocked else [], blocked.ready if blocked else False,
        change["closed_by"], change["closed_reason"],
        [_proposal_view(conn, row) for row in rows],
    )


def _proposal_view(conn: psycopg.Connection[DictRow], row: dict[str, Any]) -> ProposalView:
    pending = row["status"] == "pending"
    # A new article has no base to fall behind; an update or archive is outdated once the
    # article moved past the version it was drafted on, or was archived (M-14).
    outdated = row["status"] == "outdated" or (
        pending and row["kind"] != "new" and (row["archived"] or row["live_version"] != row["base_version"])
    )
    result, base_body = proposed_content(conn, row)
    diff = diff_lines(base_body, result.body) if pending and result is not None and base_body is not None else []
    title = row["live_title"] or (row["new_article"] or {}).get("title")
    return ProposalView(
        row["id"], row["kind"], row["status"], row["article_id"], title, row["reason"],
        row["open_questions"] or [], outdated, changes_waiting_for(conn, row["id"]) if pending else [],
        diff, result, row["decided_by"], row["decided_at"], row["decision_reason"],
    )


# ---------------------------------------------------------------------------
# The library and an article page (U-12, U-13, U-11)


@dataclass(frozen=True)
class ArticleRow:
    id: str
    title: str
    category: str
    tags: list[str]
    archived: bool


SearchBy = Literal["text", "id"]


def article_list(
    conn: psycopg.Connection[DictRow], q: str | None = None, category: str | None = None, by: SearchBy = "text"
) -> list[ArticleRow]:
    """Every article's live version by ID, archived ones last (U-12). By text, `q` must match all its words, like a
    search box (websearch_to_tsquery), unlike the write side's search, which ranks any shared word
    (core/live_articles.py). By ID, `q` is any part of the ID, case ignored: people often remember only the number."""
    rows = conn.execute(
        """
        SELECT a.id, v.title, v.category, v.tags, a.archived
        FROM articles a
        JOIN article_versions v ON v.article_id = a.id AND v.version = a.live_version
        WHERE (%(q)s::text IS NULL
               OR (%(by)s = 'text' AND v.search_text @@ websearch_to_tsquery('english', %(q)s))
               OR (%(by)s = 'id' AND a.id ILIKE '%%' || %(q)s || '%%'))
          AND (%(category)s::text IS NULL OR v.category = %(category)s)
        -- IDs are zero-padded (kb-007), so text order is number order.
        ORDER BY a.archived, a.id
        """,
        {"q": q or None, "by": by, "category": category or None},
    ).fetchall()
    return [ArticleRow(r["id"], r["title"], r["category"], r["tags"], r["archived"]) for r in rows]


@dataclass(frozen=True)
class LastChange:
    created_at: datetime
    created_by: str
    source: str  # seed, proposal, manual
    proposal_id: int | None
    change_id: str | None


@dataclass(frozen=True)
class PendingProposal:
    id: int
    change_id: str


@dataclass(frozen=True)
class ArticlePage:
    id: str
    title: str
    category: str
    tags: list[str]
    body: str
    version: int
    archived: bool
    last_change: LastChange
    pending_proposal: PendingProposal | None  # locks Edit and Archive (M-24)


def article_page(conn: psycopg.Connection[DictRow], article_id: str) -> ArticlePage | None:
    row = conn.execute(
        """
        SELECT a.id, a.archived, v.version, v.title, v.category, v.tags, v.body,
               v.created_at, v.created_by, v.source, v.proposal_id, p.change_id
        FROM articles a
        JOIN article_versions v ON v.article_id = a.id AND v.version = a.live_version
        LEFT JOIN proposals p ON p.id = v.proposal_id
        WHERE a.id = %s
        """,
        (article_id,),
    ).fetchone()
    if row is None:
        return None
    pending = pending_proposal(conn, article_id)
    return ArticlePage(
        row["id"], row["title"], row["category"], row["tags"], row["body"], row["version"], row["archived"],
        LastChange(row["created_at"], row["created_by"], row["source"], row["proposal_id"], row["change_id"]),
        PendingProposal(pending["id"], pending["change_id"]) if pending else None,
    )


# ---------------------------------------------------------------------------
# Version history (U-19, U-20, M-18)


@dataclass(frozen=True)
class VersionRow:
    version: int
    created_at: datetime
    created_by: str
    source: str  # seed, proposal, manual
    proposal_id: int | None
    change_id: str | None
    live: bool


@dataclass(frozen=True)
class VersionPage(VersionRow):
    """A version's details (as in the list) with its content and what changed."""

    title: str
    category: str
    tags: list[str]
    body: str
    diff: list[DiffLine]  # the body against the version before; empty for version 1
    changed_fields: list[str]  # which of title, category and tags differ from the version before


_VERSIONS = """
    SELECT v.version, v.created_at, v.created_by, v.source, v.proposal_id, p.change_id,
           v.version = a.live_version AS live, v.title, v.category, v.tags, v.body
    FROM article_versions v
    JOIN articles a ON a.id = v.article_id
    LEFT JOIN proposals p ON p.id = v.proposal_id
    WHERE v.article_id = %(article_id)s
"""


def _version_row(r: dict[str, Any]) -> VersionRow:
    return VersionRow(r["version"], r["created_at"], r["created_by"], r["source"], r["proposal_id"], r["change_id"], r["live"])


def article_versions(conn: psycopg.Connection[DictRow], article_id: str) -> list[VersionRow] | None:
    """Every version of an article, newest first; None for an unknown article (every article has version 1)."""
    rows = conn.execute(_VERSIONS + " ORDER BY v.version DESC", {"article_id": article_id}).fetchall()
    return [_version_row(r) for r in rows] or None


def version_page(conn: psycopg.Connection[DictRow], article_id: str, version: int) -> VersionPage | None:
    """One version with what changed from the one before it (U-20)."""
    rows = conn.execute(
        _VERSIONS + " AND v.version IN (%(version)s, %(version)s - 1) ORDER BY v.version DESC",
        {"article_id": article_id, "version": version},
    ).fetchall()
    if not rows or rows[0]["version"] != version:
        return None
    this, before = rows[0], rows[1] if len(rows) > 1 else None
    diff = diff_lines(before["body"], this["body"]) if before else []
    changed = [f for f in ("title", "category", "tags") if before and before[f] != this[f]]
    return VersionPage(
        **vars(_version_row(this)), title=this["title"], category=this["category"], tags=this["tags"], body=this["body"],
        diff=diff, changed_fields=changed,
    )
