"""The lessons through the endpoints: tests Les-1, Les-2, Les-6, Les-10, Les-15 and Les-16 from
src/knowledge_brain/maintenance/learning/spec.md. Same setup as test_ui_api.py: the app on the
test database, a fake model and embedder, three small articles."""

from typing import Any

import psycopg
from fake_services import FakeModel
from fastapi.testclient import TestClient
from psycopg.rows import DictRow

# Fixtures and helpers shared with the other endpoint tests; pytest finds the fixtures by name.
from test_ui_api import EDITED, AppFactory, add_change, add_proposal, articles_file, make_client, one  # noqa: F401

from knowledge_brain.maintenance.learning.lessons import LESSON_FAILED
from knowledge_brain.maintenance.learning.write_lesson import WriteLessonAnswer

LESSON = "When a plan limit changes, update the number in the article. Don't propose archiving it."


def add(action: str = "add", text: str = LESSON) -> WriteLessonAnswer:
    return WriteLessonAnswer(reason="r", action=action, text=text, replaces=[])  # type: ignore[arg-type]


def setup_proposals(db: psycopg.Connection[DictRow]) -> list[int]:
    add_change(db, "CHG-A", "processed", 1)
    return [add_proposal(db, "CHG-A", "update", "kb-001"), add_proposal(db, "CHG-A", "update", "kb-002")]


def lesson_rows(db: psycopg.Connection[DictRow]) -> list[dict[str, Any]]:
    db.commit()
    return db.execute("SELECT * FROM lessons ORDER BY id").fetchall()


def test_les_1_a_reject_with_a_reason_answers_with_the_lesson(db: psycopg.Connection[DictRow], make_client: AppFactory) -> None:
    client = make_client(model=FakeModel([add()]))
    [pid, _] = setup_proposals(db)

    body = client.post(f"/api/proposals/{pid}/reject", json={"who": "dana", "reason": "Update the number, don't archive."}).json()

    assert body["outcome"] == "rejected"
    assert body["lesson"]["outcome"] == "added" and body["lesson"]["text"] == LESSON
    assert [row["text"] for row in lesson_rows(db)] == [LESSON]


def test_les_2_a_reject_with_no_reason_learns_nothing(db: psycopg.Connection[DictRow], make_client: AppFactory) -> None:
    model = FakeModel([])
    client = make_client(model=model)
    [first, second] = setup_proposals(db)

    assert client.post(f"/api/proposals/{first}/reject", json={"who": "dana"}).json()["lesson"] is None
    assert client.post(f"/api/proposals/{second}/reject", json={"who": "dana", "reason": "  "}).json()["lesson"] is None
    assert model.prompts == [] and lesson_rows(db) == []


def test_les_6_edit_and_accept_with_a_lesson(db: psycopg.Connection[DictRow], make_client: AppFactory) -> None:
    model = FakeModel([add()])
    client = make_client(model=model)
    [with_lesson, without] = setup_proposals(db)

    body = client.post(f"/api/proposals/{with_lesson}/accept", json={"who": "dana", "edited": EDITED, "lesson": "keep it short"}).json()
    assert body["outcome"] == "accepted" and body["lesson"]["outcome"] == "added"
    assert one(db, "SELECT title FROM article_versions WHERE article_id = 'kb-001' AND version = 2")["title"] == EDITED["title"]
    assert [(row["source"], row["source_text"]) for row in lesson_rows(db)] == [("edit", "keep it short")]

    body = client.post(f"/api/proposals/{without}/accept", json={"who": "dana", "edited": EDITED}).json()
    assert body["lesson"] is None and len(model.prompts) == 1


def test_les_6_a_lesson_with_a_plain_accept_is_refused(db: psycopg.Connection[DictRow], make_client: AppFactory) -> None:
    client = make_client(model=FakeModel([add()]))
    [pid, _] = setup_proposals(db)

    response = client.post(f"/api/proposals/{pid}/accept", json={"who": "dana", "lesson": "keep it short"})

    assert response.status_code == 422
    assert one(db, "SELECT status FROM proposals WHERE id = %s", pid)["status"] == "pending"
    assert lesson_rows(db) == []


def test_les_10_a_failed_lesson_still_answers_200_with_no_details(db: psycopg.Connection[DictRow], make_client: AppFactory) -> None:
    client = make_client(model=FakeModel([], fail_on_call=1))
    [pid, _] = setup_proposals(db)

    response = client.post(f"/api/proposals/{pid}/reject", json={"who": "dana", "reason": "Update the number."})

    assert response.status_code == 200 and response.json()["outcome"] == "rejected"
    assert response.json()["lesson"] == {"outcome": "failed", "message": LESSON_FAILED, "lesson_id": None, "text": None, "replaced": []}
    assert "fake model failure" not in response.text


def test_les_15_and_16_the_list_and_delete(db: psycopg.Connection[DictRow], make_client: AppFactory) -> None:
    client = make_client(model=FakeModel([add(text="first lesson"), add(text="second lesson")]))
    [first, second] = setup_proposals(db)
    client.post(f"/api/proposals/{first}/reject", json={"who": "dana", "reason": "one"})
    client.post(f"/api/proposals/{second}/reject", json={"who": "noa", "reason": "two"})

    listed = client.get("/api/lessons").json()
    assert [(row["text"], row["created_by"], row["proposal_id"], row["change_id"]) for row in listed] == [
        ("second lesson", "noa", second, "CHG-A"),
        ("first lesson", "dana", first, "CHG-A"),
    ]

    lesson_id = listed[0]["id"]
    assert client.post(f"/api/lessons/{lesson_id}/delete", json={"who": "dana"}).status_code == 200
    assert [row["text"] for row in client.get("/api/lessons").json()] == ["first lesson"]
    deleted = one(db, "SELECT deleted_by, deleted_at FROM lessons WHERE id = %s", lesson_id)
    assert deleted["deleted_by"] == "dana" and deleted["deleted_at"] is not None

    assert client.post(f"/api/lessons/{lesson_id}/delete", json={"who": "dana"}).status_code == 404
    assert client.post("/api/lessons/999/delete", json={"who": "dana"}).status_code == 404
    assert client.post(f"/api/lessons/{listed[1]['id']}/delete", json={}).status_code == 422
