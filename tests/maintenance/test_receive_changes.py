"""Recording and claiming changes: src/knowledge_brain/maintenance/spec.md tests Recv-1 and Recv-2 (requirement M-3)."""

import threading
from datetime import UTC, datetime

import psycopg
from psycopg.rows import DictRow

from knowledge_brain.core.db import connect
from knowledge_brain.maintenance.receive_changes import ProductChange, claim_change, record_change

CHG_001 = ProductChange(
    id="CHG-001",
    source="channel",
    published_at=datetime(2026, 11, 16, tzinfo=UTC),
    title="Higher monthly automation limits",
    change_type="update",
    plans_affected=["Standard", "Pro"],
    description="Standard plan: from 250 to 1,000 actions per month.",
)


def test_recv_1_same_change_twice_is_recorded_once(db: psycopg.Connection[DictRow]) -> None:
    first = record_change(db, CHG_001)
    second = record_change(db, CHG_001)

    assert first is True
    assert second is False
    rows = db.execute("SELECT id, status FROM changes").fetchall()
    assert rows == [{"id": "CHG-001", "status": "received"}]


def test_recv_2_two_runs_claim_at_once_exactly_one_wins(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    record_change(db, CHG_001)
    results: list[bool] = []
    # The barrier holds both threads until both are ready, so the two claims really overlap.
    barrier = threading.Barrier(2)

    def run() -> None:
        with connect(test_db_url) as conn:
            barrier.wait()
            results.append(claim_change(conn, "CHG-001"))

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == [False, True]
    row = db.execute("SELECT status FROM changes WHERE id = 'CHG-001'").fetchone()
    assert row == {"status": "processing"}


def test_a_processed_change_cannot_be_claimed_again(db: psycopg.Connection[DictRow]) -> None:
    record_change(db, CHG_001)
    claim_change(db, "CHG-001")

    assert claim_change(db, "CHG-001") is False
