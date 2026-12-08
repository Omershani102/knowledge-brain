"""The release-notes channel and the listener that checks it: src/knowledge_brain/maintenance/spec.md test Recv-3 (M-2), and M-3."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
from fake_services import FakeEmbedder
from fastapi.testclient import TestClient
from psycopg.rows import DictRow

from knowledge_brain.maintenance.channel_listener import check_channel_once
from knowledge_brain.maintenance.release_notes_channel import read_release_notes_file, published_so_far
from knowledge_brain.app.web_app import create_app

DATA = Path(__file__).parents[2] / "data"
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
