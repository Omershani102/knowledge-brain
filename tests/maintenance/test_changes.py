"""A change arriving: src/knowledge_brain/maintenance/spec.md tests Recv-1 to Recv-5 (M-2 to M-4)."""

import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from fake_services import FakeEmbedder, FakeModel
from fastapi.testclient import TestClient
from psycopg.rows import DictRow

from knowledge_brain.app.web_app import create_app
from knowledge_brain.core.db import connect
from knowledge_brain.maintenance.changes import (
    ProductChange,
    check_channel_once,
    claim_change,
    published_so_far,
    read_release_notes_file,
    record_change,
)

DATA = Path(__file__).parents[2] / "data"

# ---------------------------------------------------------------------------
# Recording and claiming (Recv-1, Recv-2, M-3)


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


# ---------------------------------------------------------------------------
# The channel and its listener (Recv-3, M-2, M-3)


START = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def released_ids(seconds_after_start: int) -> list[str]:
    release_notes = read_release_notes_file(DATA / "taskflow-product-changes.csv")
    now = START + timedelta(seconds=seconds_after_start)
    return [change.id for change in published_so_far(release_notes, START, now, interval_seconds=60)]


def test_recv_3_channel_publishes_one_change_per_interval_in_date_order() -> None:
    # A fake clock: no real waiting.
    assert released_ids(0) == ["CHG-001"]
    assert released_ids(59) == ["CHG-001"]
    assert released_ids(60) == ["CHG-001", "CHG-002"]
    assert released_ids(120) == ["CHG-001", "CHG-002", "CHG-004"]  # by date, not by ID
    assert released_ids(180) == ["CHG-001", "CHG-002", "CHG-004", "CHG-003"]
    assert released_ids(10_000) == ["CHG-001", "CHG-002", "CHG-004", "CHG-003"]


def test_release_notes_file_is_read_with_all_fields() -> None:
    chg_002 = next(c for c in read_release_notes_file(DATA / "taskflow-product-changes.csv") if c.id == "CHG-002")

    assert chg_002.change_type == "new_feature"
    assert chg_002.plans_affected == ["Standard", "Pro", "Enterprise"]
    assert chg_002.source == "channel"


def test_listener_saves_new_changes_and_skips_known_ones(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    app = create_app(
        database_url=test_db_url,
        embedder=FakeEmbedder(),
        articles_path=DATA / "taskflow-kb-articles.json",
        listen_to_channel=False,
    )
    with TestClient(app) as client:
        # The listener's fetch goes through the app's own /release-notes endpoint, as in production.
        def fetch() -> list[dict[str, object]]:
            return client.get("/release-notes").json()

        first = check_channel_once(test_db_url, fetch)
        second = check_channel_once(test_db_url, fetch)

    assert first == ["CHG-001"]  # right after start, only the first change is out
    assert second == []
    rows = db.execute("SELECT id, source, status FROM changes").fetchall()
    assert rows == [{"id": "CHG-001", "source": "channel", "status": "received"}]


# ---------------------------------------------------------------------------
# The manual change form (Recv-4, Recv-5, M-4)


ARTICLES_PATH = DATA / "taskflow-kb-articles.json"

FORM = {
    "title": "Board export now includes comments",
    "change_type": "update",
    "plans_affected": ["Pro", "Enterprise"],
    "description": "CSV exports of a board now include each item's comments.",
}


@pytest.fixture
def client(db: psycopg.Connection[DictRow], test_db_url: str) -> Iterator[TestClient]:
    # The form is processed right after it is sent (app/spec.md UT-6); here the model fails on its
    # first call, so processing ends at once as 'failed'. Processing itself is tested in UI-14.
    app = create_app(
        database_url=test_db_url, embedder=FakeEmbedder(), articles_path=ARTICLES_PATH,
        listen_to_channel=False, model=FakeModel([], fail_on_call=1),
    )
    with TestClient(app) as test_client:
        yield test_client


def test_recv_4_manual_change_is_recorded_as_man_001_with_the_time(
    client: TestClient, db: psycopg.Connection[DictRow]
) -> None:
    response = client.post("/api/changes", json=FORM)

    assert response.status_code == 201
    assert response.json()["id"] == "MAN-001"
    row = db.execute("SELECT * FROM changes WHERE id = 'MAN-001'").fetchone()
    assert row is not None
    assert row["source"] == "manual"
    assert row["title"] == FORM["title"]
    assert row["plans_affected"] == ["Pro", "Enterprise"]
    assert row["published_at"] is not None


def test_each_manual_change_gets_the_next_number(client: TestClient) -> None:
    first = client.post("/api/changes", json=FORM).json()["id"]
    second = client.post("/api/changes", json=FORM).json()["id"]

    assert (first, second) == ("MAN-001", "MAN-002")


@pytest.mark.parametrize("missing", ["title", "change_type", "plans_affected", "description"])
def test_recv_5_form_missing_a_field_is_refused_and_nothing_is_recorded(
    client: TestClient, db: psycopg.Connection[DictRow], missing: str
) -> None:
    form = {key: value for key, value in FORM.items() if key != missing}

    response = client.post("/api/changes", json=form)

    assert response.status_code == 422
    assert missing in str(response.json()["detail"])  # the message names the missing field
    count = db.execute("SELECT count(*) AS n FROM changes").fetchone()
    assert count is not None and count["n"] == 0


def test_empty_text_and_unknown_plan_are_refused(client: TestClient) -> None:
    assert client.post("/api/changes", json={**FORM, "title": ""}).status_code == 422
    assert client.post("/api/changes", json={**FORM, "plans_affected": []}).status_code == 422
    assert client.post("/api/changes", json={**FORM, "plans_affected": ["Gold"]}).status_code == 422
