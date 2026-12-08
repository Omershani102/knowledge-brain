"""Recording and claiming product changes (src/knowledge_brain/maintenance/spec.md T-3 steps 1 and 2, M-3).

A change from the channel and a manual change have the same shape (M-4, D-6), so
everything after recording treats them the same.
"""

from datetime import UTC, datetime
from typing import Literal

import psycopg
from psycopg.rows import DictRow
from pydantic import BaseModel, Field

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
    """Turn a filled-in form into a change (M-4): the system adds the ID and the time.

    The form was already checked when it was built (all four fields present and valid),
    so from here on a manual change is handled exactly like one from the channel.
    """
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
