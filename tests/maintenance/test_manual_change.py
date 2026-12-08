"""The manual change form's backend: src/knowledge_brain/maintenance/spec.md tests Recv-4 and Recv-5 (requirement M-4), at /api/changes (src/knowledge_brain/app/spec.md UT-2)."""

from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from fake_services import FakeEmbedder, FakeModel
from fastapi.testclient import TestClient
from psycopg.rows import DictRow

from knowledge_brain.app.web_app import create_app

ARTICLES_PATH = Path(__file__).parents[2] / "data" / "taskflow-kb-articles.json"

FORM = {
    "title": "Board export now includes comments",
    "change_type": "update",
    "plans_affected": ["Pro", "Enterprise"],
    "description": "CSV exports of a board now include each item's comments.",
}


@pytest.fixture
def client(db: psycopg.Connection[DictRow], test_db_url: str) -> Iterator[TestClient]:
    # The form is now processed right after it is sent (D-34); here the model fails on its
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
