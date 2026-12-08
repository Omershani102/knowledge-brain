"""A change arriving: recording and claiming, the mock channel, and its listener (maintenance/spec.md T-3, T-6).

A channel change and a manual change have the same shape (M-4). Recording is safe to repeat
and claiming is one conditional UPDATE, so a change is never processed twice (M-3).
"""

import csv
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
import psycopg
from psycopg.rows import DictRow
from pydantic import BaseModel, Field, ValidationError

from knowledge_brain.core.db import connect

log = logging.getLogger("knowledge_brain.channel")

# ---------------------------------------------------------------------------
# Recording and claiming

ChangeType = Literal["update", "new_feature", "deprecation"]
# The plans that appear in the articles; a fixed list so the form offers them as choices.
Plan = Literal["Free", "Basic", "Standard", "Pro", "Enterprise"]


class ManualChangeForm(BaseModel):
    """The four fields a person fills in on the manual form (M-4), all required."""

    title: str = Field(min_length=1)
    change_type: ChangeType
    plans_affected: list[Plan] = Field(min_length=1)
    description: str = Field(min_length=1)


class ProductChange(ManualChangeForm):
    id: str  # 'CHG-001' from the channel, 'MAN-001' for a manual change
    source: Literal["channel", "manual"]
    published_at: datetime


def record_change(conn: psycopg.Connection[DictRow], change: ProductChange) -> bool:
    """Save a change with status 'received'. Returns False if its ID is already recorded.

    ON CONFLICT DO NOTHING: the primary key decides, so the same change arriving twice
    (or from two runs at once) is stored once, with no check-then-insert gap.
    """
    with conn.transaction():
        row = conn.execute(
            """
            INSERT INTO changes (id, source, published_at, title, change_type, plans_affected, description)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            RETURNING id
            """,
            (
                change.id,
                change.source,
                change.published_at,
                change.title,
                change.change_type,
                change.plans_affected,
                change.description,
            ),
        ).fetchone()
    return row is not None


def save_manual_change(conn: psycopg.Connection[DictRow], form: ManualChangeForm) -> ProductChange:
    """Turn a checked form into a change: the system adds the ID and the time (M-4)."""
    with conn.transaction():
        row = conn.execute("SELECT nextval('manual_change_number') AS n").fetchone()
        assert row is not None
        change = ProductChange(
            id=f"MAN-{row['n']:03d}",
            source="manual",
            published_at=datetime.now(UTC),
            **form.model_dump(),
        )
        record_change(conn, change)
    return change


def claim_change(conn: psycopg.Connection[DictRow], change_id: str) -> bool:
    """Move a change from 'received' to 'processing'. Returns True only for the run that did it.

    One statement: Postgres locks the row while it updates, so if two runs claim at once
    the second sees the status is no longer 'received' and updates nothing.
    """
    with conn.transaction():
        row = conn.execute(
            "UPDATE changes SET status = 'processing' WHERE id = %s AND status = 'received' RETURNING id",
            (change_id,),
        ).fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# The mock channel: releases the CSV's changes one per interval, by publish date.


def read_release_notes_file(csv_path: Path) -> list[ProductChange]:
    """All changes in the file, oldest first by published_at (not by ID: CHG-004 comes before CHG-003)."""
    with csv_path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    changes = [
        ProductChange(
            id=row["change_id"],
            source="channel",
            published_at=datetime.fromisoformat(row["published_at"]).replace(tzinfo=UTC),
            title=row["title"],
            change_type=row["change_type"],  # type: ignore[arg-type]  # pydantic checks the value
            plans_affected=row["plans_affected"].split(";"),  # type: ignore[arg-type]
            description=row["description"],
        )
        for row in rows
    ]
    return sorted(changes, key=lambda change: change.published_at)


def published_so_far(
    changes: list[ProductChange], started_at: datetime, now: datetime, interval_seconds: int
) -> list[ProductChange]:
    """The changes "published so far": the first at start, then one more every interval."""
    elapsed = (now - started_at).total_seconds()
    if elapsed < 0:
        return []
    count = int(elapsed // interval_seconds) + 1
    return changes[:count]


# ---------------------------------------------------------------------------
# The listener: reads the channel over HTTP, saves new changes, then processes waiting ones.

FetchReleaseNotes = Callable[[], list[dict[str, Any]]]


def check_channel_once(database_url: str | None, fetch: FetchReleaseNotes) -> list[str]:
    """One check: fetch the published release notes, save the new changes. Returns the IDs that were new."""
    new_ids: list[str] = []
    with connect(database_url) as conn:
        for item in fetch():
            try:
                change = ProductChange.model_validate(item)
            except ValidationError:
                # One bad post must not block the rest of the channel.
                log.warning("Skipped a release note that doesn't match the change format.")
                continue
            if record_change(conn, change):
                new_ids.append(change.id)
    return new_ids


def fetch_from_url(release_notes_url: str) -> FetchReleaseNotes:
    def fetch() -> list[dict[str, Any]]:
        response = httpx.get(release_notes_url, timeout=10)
        response.raise_for_status()
        return response.json()

    return fetch


class ChannelListener:
    """Runs check_channel_once every few seconds on a background thread until stopped."""

    def __init__(
        self,
        database_url: str | None,
        fetch: FetchReleaseNotes,
        check_seconds: int,
        process: Callable[[], object] | None = None,
    ) -> None:
        self._database_url = database_url
        self._fetch = fetch
        self._process = process
        self._check_seconds = check_seconds
        # An Event instead of time.sleep: stop() wakes the thread at once instead of
        # waiting out the rest of the interval.
        self._stop = threading.Event()
        # daemon: the thread never keeps the process alive on its own.
        self._thread = threading.Thread(target=self._run, name="channel-listener", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                new_ids = check_channel_once(self._database_url, self._fetch)
                if new_ids:
                    log.info("New changes from the channel: %s", ", ".join(new_ids))
            except Exception as exc:
                # A failed check is a result, not a crash: log it and try again next time.
                log.warning("Channel check failed (%s); will retry.", type(exc).__name__)
            if self._process is not None:
                # Runs even when the check failed, so a manual change isn't held up by the channel.
                try:
                    self._process()
                except Exception as exc:
                    log.warning("Processing waiting changes failed (%s); will retry.", type(exc).__name__)
            self._stop.wait(self._check_seconds)
