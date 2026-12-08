"""The endpoints the screens call: tests UI-1 to UI-26, UI-28, UI-29, UI-33 and UI-34 from src/knowledge_brain/app/spec.md (UI-27 is in test_boundaries.py).

FastAPI's TestClient, a fake model and a fake embedder, the real test database. Three small
articles instead of the 30, so the fake model's answers can name every search candidate.
TestClient runs background tasks before it returns, so processing in the background
(UT-6) is finished by the time a test looks.
"""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fake_services import FakeEmbedder, FakeModel
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from knowledge_brain.app.web_app import create_app
from knowledge_brain.core.live_articles import record_gap, search_articles
from knowledge_brain.core.models import InputType
from knowledge_brain.maintenance.proposals.decide import ArticleDecision, DecideAnswer
from knowledge_brain.maintenance.proposals.draft import DraftEdits, Edit
from knowledge_brain.maintenance.review import ACCEPT_FAILED, LOCKED, OUTDATED
from knowledge_brain.maintenance.screens import Segment, diff_lines
from knowledge_brain.support_agent.agent import FAILED, AnswerDraft, Citation, StandaloneQuestion

LIMITS = "Plan limits:\n\n- **Standard:** 250 actions per month.\n- **Pro:** 25,000 actions per month."
GANTT = "The Classic Gantt view shows items on a timeline. Dependencies are set in the Gantt view."
BOARDS = "A board holds items in groups. Older boards were shown as a Gantt chart."
ARTICLES = [
    {"id": "kb-001", "title": "Automation limits", "category": "Automations", "tags": ["automations", "limits"], "body": LIMITS},
    {"id": "kb-002", "title": "Classic Gantt view", "category": "Views", "tags": ["gantt", "views"], "body": GANTT},
    {"id": "kb-003", "title": "Board basics", "category": "Boards", "tags": ["boards"], "body": BOARDS},
]
UPDATE_EDITS = [{"find": "250 actions", "replace": "1,000 actions"}]
NEW_ARTICLE = {"title": "Run history", "category": "Automations", "tags": ["runs"], "body": "Run history lists runs."}
EDITED = {"title": "Automation limits by plan", "category": "Plans & Billing", "tags": ["limits", "plans"], "body": "Standard: 1,500."}
FORM = {
    "title": "Higher Standard limit",
    "change_type": "update",
    "plans_affected": ["Standard"],
    "description": "Standard now gets 1,000 actions per month.",
}


@pytest.fixture
def articles_file(tmp_path: Path) -> Path:
    path = tmp_path / "articles.json"
    rows = [{**a, "url": f"https://help.example/{a['id']}", "updated_at": "2026-11-01T00:00:00Z"} for a in ARTICLES]
    path.write_text(json.dumps(rows), encoding="utf-8")
    return path


AppFactory = Callable[..., TestClient]


@pytest.fixture
def make_client(db: psycopg.Connection[DictRow], test_db_url: str, articles_file: Path) -> Iterator[AppFactory]:
    """Start the app on the test database; the startup loads the three articles."""
    clients: list[TestClient] = []

    def make(model: FakeModel | None = None, embedder: Any = None, web_dist: Path | None = None) -> TestClient:
        app = create_app(
            database_url=test_db_url, embedder=embedder or FakeEmbedder(), articles_path=articles_file,
            listen_to_channel=False, model=model or FakeModel([]), web_dist=web_dist or Path("no-build"),
        )
        client = TestClient(app)
        client.__enter__()  # runs the startup (lifespan), as `with TestClient(app)` would
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client: AppFactory) -> TestClient:
    return make_client()


# ---------------------------------------------------------------------------
# Helpers: changes and proposals written straight to the database


def add_change(db: psycopg.Connection[DictRow], change_id: str, status: str, day: int, **extra: Any) -> None:
    db.execute(
        """
        INSERT INTO changes (id, source, published_at, title, change_type, plans_affected, description, status, blocked_by)
        VALUES (%s, 'channel', make_timestamptz(2026, 12, %s, 0, 0, 0, 'UTC'), %s, 'update', '{Standard}', %s, %s, %s)
        """,
        (change_id, day, f"title {change_id}", extra.get("description", FORM["description"]), status, extra.get("blocked_by")),
    )
    db.commit()


def add_proposal(
    db: psycopg.Connection[DictRow], change_id: str, kind: str, article_id: str | None, status: str = "pending", **extra: Any
) -> int:
    row = db.execute(
        """
        INSERT INTO proposals (change_id, article_id, kind, base_version, edits, new_article, open_questions, reason, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
        """,
        (
            change_id, article_id, kind, None if kind == "new" else extra.get("base_version", 1),
            Jsonb(extra.get("edits", UPDATE_EDITS)) if kind == "update" else None,
            Jsonb(NEW_ARTICLE) if kind == "new" else None,
            extra.get("open_questions", ["Who can see it?"]) if kind == "new" else None,
            f"reason for {kind}", status,
        ),
    ).fetchone()
    db.commit()
    assert row is not None
    return row["id"]


def one(db: psycopg.Connection[DictRow], query: str, *params: object) -> dict[str, Any]:
    db.commit()  # a new snapshot: see what the app wrote
    row = db.execute(query, params).fetchone()
    assert row is not None
    return row


def live_version(db: psycopg.Connection[DictRow], article_id: str) -> int:
    return one(db, "SELECT live_version FROM articles WHERE id = %s", article_id)["live_version"]


def proposal_on(page: dict[str, Any], proposal_id: int) -> dict[str, Any]:
    return next(p for p in page["proposals"] if p["id"] == proposal_id)


def processing_answers() -> list[object]:
    """What the fake model answers when a change raises the Standard limit: update kb-001, nothing else."""
    decide = DecideAnswer(
        decisions=[
            ArticleDecision(article_id="kb-001", evidence=["- **Standard:** 250 actions per month."], reason="r", action="update"),
            ArticleDecision(article_id="kb-002", evidence=[], reason="r", action="none"),
            ArticleDecision(article_id="kb-003", evidence=[], reason="r", action="none"),
        ],
        needs_new_article=False,
        new_article_reason="",
    )
    return [decide, DraftEdits(edits=[Edit(find="250 actions", replace="1,000 actions")], reason="new Standard limit")]


@pytest.fixture
def queue_setup(db: psycopg.Connection[DictRow], client: TestClient) -> dict[str, int]:
    """CHG-A has two pending proposals; CHG-B is blocked by the first; and one change in every other state."""
    add_change(db, "CHG-A", "processed", 1)
    first = add_proposal(db, "CHG-A", "update", "kb-001")
    second = add_proposal(db, "CHG-A", "archive", "kb-002")
    add_change(db, "CHG-B", "blocked", 2, blocked_by=[first])
    add_change(db, "CHG-C", "failed", 3)
    add_change(db, "CHG-D", "processing", 4)
    add_change(db, "CHG-E", "processed", 5)
    add_proposal(db, "CHG-E", "update", "kb-003", status="accepted")
    add_change(db, "CHG-F", "not_relevant", 6)
    return {"first": first, "second": second}


# ---------------------------------------------------------------------------
# The queue


def test_ui_1_the_queue_lists_what_needs_attention_in_order(client: TestClient, queue_setup: dict[str, int]) -> None:
    body = client.get("/api/queue").json()

    assert [(c["id"], c["group"], c["pending_count"]) for c in body["changes"]] == [
        ("CHG-B", "attention", 0), ("CHG-C", "attention", 0), ("CHG-D", "processing", 0), ("CHG-A", "review", 2),
    ]
    assert body["pending_total"] == 2


def test_ui_2_a_blocked_change_shows_what_it_waits_for_then_ready(client: TestClient, queue_setup: dict[str, int]) -> None:
    blocked = client.get("/api/queue").json()["changes"][0]
    assert blocked["ready"] is False
    assert [(b["proposal_id"], b["change_id"], b["article_id"]) for b in blocked["waits_for"]] == [(queue_setup["first"], "CHG-A", "kb-001")]

    client.post(f"/api/proposals/{queue_setup['first']}/reject", json={"who": "dana"})

    assert client.get("/api/queue").json()["changes"][0]["ready"] is True


# ---------------------------------------------------------------------------
# A change page


def test_ui_3_the_diff_shows_exactly_what_changes(client: TestClient, queue_setup: dict[str, int]) -> None:
    diff = proposal_on(client.get("/api/changes/CHG-A").json(), queue_setup["first"])["diff"]

    changed = [line for line in diff if line["kind"] != "same"]
    assert changed == [
        {"kind": "removed", "segments": [
            {"text": "- **Standard:** ", "changed": False}, {"text": "250", "changed": True}, {"text": " actions per month.", "changed": False},
        ]},
        {"kind": "added", "segments": [
            {"text": "- **Standard:** ", "changed": False}, {"text": "1,000", "changed": True}, {"text": " actions per month.", "changed": False},
        ]},
    ]

    def body(kind_left_out: str) -> str:
        return "\n".join("".join(s["text"] for s in line["segments"]) for line in diff if line["kind"] != kind_left_out)

    assert body("added") == LIMITS
    assert body("removed") == LIMITS.replace("250 actions", "1,000 actions")


def test_ui_3_a_full_stop_is_not_a_new_word() -> None:
    lines = diff_lines("Items as bars across time", "Items as bars across time. Also dependencies.")

    assert [line.kind for line in lines] == ["removed", "added"]
    assert lines[1].segments == [Segment("Items as bars across time", False), Segment(". Also dependencies.", True)]


def test_ui_4_a_new_article_shows_its_text_and_questions_an_archive_its_reason(
    db: psycopg.Connection[DictRow], client: TestClient, queue_setup: dict[str, int]
) -> None:
    new = add_proposal(db, "CHG-A", "new", None)
    page = client.get("/api/changes/CHG-A").json()

    new_view = proposal_on(page, new)
    assert new_view["result"] == NEW_ARTICLE and new_view["open_questions"] == ["Who can see it?"] and new_view["diff"] == []
    archive_view = proposal_on(page, queue_setup["second"])
    assert archive_view["diff"] == [] and archive_view["result"] is None and archive_view["reason"] == "reason for archive"


def test_ui_5_an_outdated_proposal_is_shown_and_cant_be_accepted(
    db: psycopg.Connection[DictRow], client: TestClient, queue_setup: dict[str, int]
) -> None:
    # The article moves on by a route that skips the lock, as it could only in a race (M-14).
    db.execute(
        "INSERT INTO article_versions (article_id, version, title, category, tags, body, embedding, created_by, source)"
        " SELECT article_id, 2, title, category, tags, 'Moved on.', embedding, 'x', 'manual' FROM article_versions WHERE article_id = 'kb-001'"
    )
    db.execute("UPDATE articles SET live_version = 2 WHERE id = 'kb-001'")
    db.commit()

    assert proposal_on(client.get("/api/changes/CHG-A").json(), queue_setup["first"])["outdated"] is True
    response = client.post(f"/api/proposals/{queue_setup['first']}/accept", json={"who": "dana"})
    assert response.status_code == 409 and response.json()["message"] == OUTDATED
    assert live_version(db, "kb-001") == 2


def test_ui_6_a_proposal_says_which_changes_wait_for_it(client: TestClient, queue_setup: dict[str, int]) -> None:
    page = client.get("/api/changes/CHG-A").json()

    assert proposal_on(page, queue_setup["first"])["waiting_changes"] == ["CHG-B"]
    assert proposal_on(page, queue_setup["second"])["waiting_changes"] == []


def test_ui_7_a_decided_proposal_shows_who_when_and_why(client: TestClient, queue_setup: dict[str, int]) -> None:
    client.post(f"/api/proposals/{queue_setup['first']}/reject", json={"who": "dana", "reason": "wrong plan"})

    view = proposal_on(client.get("/api/changes/CHG-A").json(), queue_setup["first"])
    assert (view["status"], view["decided_by"], view["decision_reason"]) == ("rejected", "dana", "wrong plan")
    assert view["decided_at"] is not None


# ---------------------------------------------------------------------------
# Accept and reject


def test_ui_8_accept_puts_the_new_text_live(db: psycopg.Connection[DictRow], client: TestClient, queue_setup: dict[str, int]) -> None:
    response = client.post(f"/api/proposals/{queue_setup['first']}/accept", json={"who": "dana"})

    assert response.status_code == 200 and response.json()["outcome"] == "accepted"
    article = client.get("/api/articles/kb-001").json()
    assert article["version"] == 2 and "1,000 actions" in article["body"]


def test_ui_9_edit_and_accept_stores_all_four_fields(db: psycopg.Connection[DictRow], client: TestClient, queue_setup: dict[str, int]) -> None:
    response = client.post(f"/api/proposals/{queue_setup['first']}/accept", json={"who": "dana", "edited": EDITED})

    assert response.status_code == 200
    article = client.get("/api/articles/kb-001").json()
    assert {k: article[k] for k in EDITED} == EDITED
    proposal = one(db, "SELECT edits, final_article FROM proposals WHERE id = %s", queue_setup["first"])
    assert proposal["final_article"] == EDITED and proposal["edits"] == UPDATE_EDITS


@pytest.mark.parametrize("bad", [{"category": "Gardening"}, {"title": ""}, {"body": ""}])
def test_ui_10_edit_and_accept_with_bad_content_is_refused(
    db: psycopg.Connection[DictRow], client: TestClient, queue_setup: dict[str, int], bad: dict[str, str]
) -> None:
    response = client.post(f"/api/proposals/{queue_setup['first']}/accept", json={"who": "dana", "edited": {**EDITED, **bad}})

    assert response.status_code == 422
    assert live_version(db, "kb-001") == 1


def test_ui_11_reject_stores_the_reason_and_leaves_the_article(
    db: psycopg.Connection[DictRow], client: TestClient, queue_setup: dict[str, int]
) -> None:
    response = client.post(f"/api/proposals/{queue_setup['first']}/reject", json={"who": "dana", "reason": "wrong plan"})

    assert response.status_code == 200 and response.json()["outcome"] == "rejected"
    assert one(db, "SELECT decision_reason FROM proposals WHERE id = %s", queue_setup["first"])["decision_reason"] == "wrong plan"
    assert live_version(db, "kb-001") == 1


class FailsOnAccept(FakeEmbedder):
    """Works for the startup load, fails when an accepted text is embedded."""

    def embed(self, texts: list[str], input_type: InputType, *, step: str, change_id: str | None = None) -> list[list[float]]:
        if step == "accept":
            raise RuntimeError("voyage said: secret-host:1234 is down")
        return super().embed(texts, input_type, step=step, change_id=change_id)


def test_ui_12_a_failed_accept_says_retry_with_no_details(
    db: psycopg.Connection[DictRow], make_client: AppFactory
) -> None:
    client = make_client(embedder=FailsOnAccept())
    add_change(db, "CHG-A", "processed", 1)
    pid = add_proposal(db, "CHG-A", "update", "kb-001")

    response = client.post(f"/api/proposals/{pid}/accept", json={"who": "dana"})

    assert response.status_code == 503 and response.json()["message"] == ACCEPT_FAILED
    assert "secret" not in response.text and "voyage" not in response.text
    assert one(db, "SELECT status FROM proposals WHERE id = %s", pid)["status"] == "pending"


def test_ui_13_accepting_a_decided_proposal_is_a_conflict(client: TestClient, queue_setup: dict[str, int]) -> None:
    assert client.post(f"/api/proposals/{queue_setup['first']}/accept", json={"who": "dana"}).status_code == 200
    assert client.post(f"/api/proposals/{queue_setup['first']}/accept", json={"who": "dana"}).status_code == 409


# ---------------------------------------------------------------------------
# Changes


def test_ui_14_a_manual_change_is_processed_right_after_it_is_sent(db: psycopg.Connection[DictRow], make_client: AppFactory) -> None:
    client = make_client(model=FakeModel(processing_answers()))

    response = client.post("/api/changes", json=FORM)

    assert response.status_code == 201 and response.json()["id"] == "MAN-001"
    assert one(db, "SELECT status FROM changes WHERE id = 'MAN-001'")["status"] == "processed"
    proposal = one(db, "SELECT article_id, kind FROM proposals WHERE change_id = 'MAN-001'")
    assert (proposal["article_id"], proposal["kind"]) == ("kb-001", "update")


def test_ui_15_retry_processes_a_failed_change_and_refuses_a_still_blocked_one(
    db: psycopg.Connection[DictRow], make_client: AppFactory
) -> None:
    model = FakeModel(processing_answers())
    client = make_client(model=model)
    add_change(db, "CHG-C", "failed", 3)

    response = client.post("/api/changes/CHG-C/retry")

    assert response.status_code == 202
    assert one(db, "SELECT status FROM changes WHERE id = 'CHG-C'")["status"] == "processed"

    blocker = one(db, "SELECT id FROM proposals WHERE change_id = 'CHG-C'")["id"]
    add_change(db, "CHG-B", "blocked", 4, blocked_by=[blocker])
    calls = len(model.prompts)
    refused = client.post("/api/changes/CHG-B/retry")
    assert refused.status_code == 409 and refused.json()["waits_for"] == [blocker]
    assert len(model.prompts) == calls  # no model call


def test_ui_16_not_relevant_closes_a_blocked_change_but_not_a_processed_one(
    db: psycopg.Connection[DictRow], client: TestClient, queue_setup: dict[str, int]
) -> None:
    response = client.post("/api/changes/CHG-B/not-relevant", json={"who": "dana", "reason": "already done"})

    assert response.status_code == 200
    assert "CHG-B" not in [c["id"] for c in client.get("/api/queue").json()["changes"]]
    row = one(db, "SELECT closed_by, closed_reason FROM changes WHERE id = 'CHG-B'")
    assert (row["closed_by"], row["closed_reason"]) == ("dana", "already done")
    assert client.post("/api/changes/CHG-E/not-relevant", json={"who": "dana"}).status_code == 409


# ---------------------------------------------------------------------------
# Articles


def test_ui_17_the_library_lists_filters_and_searches_archived_last(db: psycopg.Connection[DictRow], client: TestClient) -> None:
    db.execute("UPDATE articles SET archived = true WHERE id = 'kb-001'")
    db.commit()

    listed = client.get("/api/articles").json()
    assert [(a["id"], a["archived"]) for a in listed] == [("kb-002", False), ("kb-003", False), ("kb-001", True)]
    assert [a["id"] for a in client.get("/api/articles", params={"category": "Views"}).json()] == ["kb-002"]
    assert [a["id"] for a in client.get("/api/articles", params={"q": "Gantt"}).json()] == ["kb-002", "kb-003"]
    # By ID, whole or in part, in any case: a support agent often remembers only the number.
    for q in ("kb-002", "002", "KB-002"):
        assert [a["id"] for a in client.get("/api/articles", params={"q": q, "by": "id"}).json()] == ["kb-002"]
    # The two searches are separate: an ID is not a word in the text.
    assert client.get("/api/articles", params={"q": "kb-002", "by": "text"}).json() == []
    assert client.get("/api/articles", params={"q": "kb-002", "by": "title"}).status_code == 422
    db.execute("UPDATE articles SET archived = true WHERE id = 'kb-002'")
    db.commit()
    found = client.get("/api/articles", params={"q": "Gantt"}).json()
    assert [(a["id"], a["archived"]) for a in found] == [("kb-003", False), ("kb-002", True)]


def test_ui_18_an_article_page_shows_its_version_last_change_and_lock(
    db: psycopg.Connection[DictRow], client: TestClient, queue_setup: dict[str, int]
) -> None:
    client.post(f"/api/proposals/{queue_setup['first']}/accept", json={"who": "dana"})

    accepted = client.get("/api/articles/kb-001").json()
    assert accepted["version"] == 2
    assert {k: accepted["last_change"][k] for k in ("created_by", "source", "proposal_id", "change_id")} == {
        "created_by": "dana", "source": "proposal", "proposal_id": queue_setup["first"], "change_id": "CHG-A",
    }
    assert accepted["pending_proposal"] is None
    assert client.get("/api/articles/kb-002").json()["pending_proposal"] == {"id": queue_setup["second"], "change_id": "CHG-A"}

    db.execute("UPDATE articles SET archived = true WHERE id = 'kb-003'")
    db.commit()
    archived = client.get("/api/articles/kb-003")
    assert archived.status_code == 200 and archived.json()["archived"] is True


def test_ui_19_a_manual_edit_of_all_four_fields_goes_live(db: psycopg.Connection[DictRow], client: TestClient) -> None:
    response = client.put("/api/articles/kb-002", json={"who": "dana", **EDITED})

    assert response.status_code == 200 and response.json()["version"] == 2
    article = client.get("/api/articles/kb-002").json()
    assert {k: article[k] for k in EDITED} == EDITED and article["last_change"]["source"] == "manual"


def test_ui_20_a_locked_article_cant_be_edited_or_archived(
    db: psycopg.Connection[DictRow], client: TestClient, queue_setup: dict[str, int]
) -> None:
    edit = client.put("/api/articles/kb-001", json={"who": "dana", **EDITED})
    archive = client.post("/api/articles/kb-001/archive", json={"who": "dana"})

    for response in (edit, archive):
        assert response.status_code == 409
        assert response.json()["message"] == LOCKED and response.json()["blocking_proposal"] == queue_setup["first"]
    assert live_version(db, "kb-001") == 1
    assert one(db, "SELECT archived FROM articles WHERE id = 'kb-001'")["archived"] is False


def test_ui_21_a_manual_archive_hides_the_article_from_the_agent(
    db: psycopg.Connection[DictRow], client: TestClient, test_db_url: str
) -> None:
    response = client.post("/api/articles/kb-002/archive", json={"who": "dana"})

    assert response.status_code == 200
    assert client.get("/api/articles/kb-002").json()["archived"] is True
    db.commit()
    found = search_articles(db, FakeEmbedder(), "Classic Gantt view", "hybrid", 5)
    assert "kb-002" not in [a.article_id for a in found]


# ---------------------------------------------------------------------------
# Gaps and ask


def test_ui_22_gaps_come_newest_first_with_their_reason(db: psycopg.Connection[DictRow], client: TestClient) -> None:
    record_gap(db, "Can I export to PDF?", "not_covered")
    record_gap(db, "What is the Pro limit?", "not_verified")
    db.commit()

    gaps = client.get("/api/gaps").json()
    assert [(g["question"], g["reason"]) for g in gaps] == [
        ("What is the Pro limit?", "not_verified"), ("Can I export to PDF?", "not_covered"),
    ]
    assert all(g["asked_at"] for g in gaps)


def test_ui_23_ask_sends_the_conversation_and_returns_the_full_question_and_sources(make_client: AppFactory) -> None:
    model = FakeModel([
        StandaloneQuestion(question="What is the monthly automation limit on the Pro plan?"),
        AnswerDraft(
            citations=[Citation(article_id="kb-001", quote="Pro:** 25,000 actions per month.")],
            answer="Pro gets 25,000 actions per month [1].", reason="r", status="answered",
        ),
    ])
    client = make_client(model=model)
    history = [{"question": "What is the automation limit on Standard?", "reply_text": "250 actions per month [1]."}]

    reply = client.post("/api/ask", json={"question": "And on Pro?", "history": history}).json()

    assert "What is the automation limit on Standard?" in model.prompts[0]  # the rewrite saw the conversation
    assert reply["kind"] == "answered" and reply["question"] == "What is the monthly automation limit on the Pro plan?"
    assert reply["sources"] == [{"number": 1, "article_id": "kb-001", "title": "Automation limits", "link": "/articles/kb-001"}]


def test_ui_24_a_failed_model_call_is_a_reply_not_a_gap(db: psycopg.Connection[DictRow], make_client: AppFactory) -> None:
    client = make_client(model=FakeModel([], fail_on_call=1))

    response = client.post("/api/ask", json={"question": "What is the Standard limit?"})

    assert response.status_code == 200
    assert (response.json()["kind"], response.json()["text"]) == ("failed", FAILED)
    assert client.get("/api/gaps").json() == []


def test_ui_26_a_decline_offers_the_gap_and_yes_records_it(make_client: AppFactory) -> None:
    not_covered = AnswerDraft(citations=[], answer="", reason="Nothing about PDF.", status="not_covered")
    client = make_client(model=FakeModel([not_covered]))

    reply = client.post("/api/ask", json={"question": "Can I export a board to PDF?"}).json()

    assert reply["kind"] == "declined" and reply["gap_reason"] == "not_covered"
    assert client.get("/api/gaps").json() == []  # nothing until Yes

    response = client.post("/api/gaps", json={"question": reply["question"], "reason": reply["gap_reason"]})
    assert response.status_code == 201
    assert [(g["question"], g["reason"]) for g in client.get("/api/gaps").json()] == [
        ("Can I export a board to PDF?", "not_covered"),
    ]
    assert client.post("/api/gaps", json={"question": "x?", "reason": "typo"}).status_code == 422
    assert client.post("/api/gaps", json={"question": "  ", "reason": "not_covered"}).status_code == 422


# ---------------------------------------------------------------------------
# The app


def test_ui_25_input_without_a_name_or_over_the_limits_is_refused(client: TestClient, queue_setup: dict[str, int]) -> None:
    pid = queue_setup["first"]
    assert client.post(f"/api/proposals/{pid}/accept", json={}).status_code == 422
    assert client.post(f"/api/proposals/{pid}/accept", json={"who": "   "}).status_code == 422
    assert client.post(f"/api/proposals/{pid}/accept", json={"who": "d" * 81}).status_code == 422
    assert client.post(f"/api/proposals/{pid}/reject", json={"who": "dana", "reason": "r" * 1001}).status_code == 422
    assert client.put("/api/articles/kb-003", json={"who": "dana", **EDITED, "body": "b" * 20_001}).status_code == 422
    assert client.post("/api/ask", json={"question": "q" * 1001}).status_code == 422


def test_ui_26_screen_addresses_get_the_app_and_unknown_api_is_a_404(make_client: AppFactory, tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<div id='root'></div>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('app')", encoding="utf-8")
    client = make_client(web_dist=dist)

    screen = client.get("/articles/kb-024")
    assert "<div id='root'>" in screen.text
    assert screen.headers["cache-control"] == "no-cache"
    assert client.get("/").headers["cache-control"] == "no-cache"
    asset = client.get("/assets/app.js")
    assert asset.text == "console.log('app')"
    assert "immutable" in asset.headers["cache-control"]
    missing = client.get("/api/nothing")
    assert missing.status_code == 404 and missing.headers["content-type"].startswith("application/json")
    assert client.get("/health").json() == {"live_articles": 3}
    assert client.get("/release-notes").status_code == 200


# ---------------------------------------------------------------------------
# Versions (U-19, U-20, M-18)

V1 = {k: ARTICLES[0][k] for k in ("title", "category", "tags", "body")}
V2 = {**V1, "body": LIMITS.replace("250 actions", "1,000 actions")}
V3 = {**V2, "title": "Automation limits by plan"}


@pytest.fixture
def history(db: psycopg.Connection[DictRow], client: TestClient) -> int:
    """kb-001 with three versions: v1 loaded, v2 from an accepted proposal of CHG-A, v3 a manual edit of the title."""
    add_change(db, "CHG-A", "processed", 1)
    proposal = add_proposal(db, "CHG-A", "update", "kb-001")
    assert client.post(f"/api/proposals/{proposal}/accept", json={"who": "dana"}).status_code == 200
    assert client.put("/api/articles/kb-001", json={"who": "noa", **V3}).status_code == 200
    return proposal


def test_ui_28_an_article_lists_its_versions_newest_first(client: TestClient, history: int) -> None:
    versions = client.get("/api/articles/kb-001/versions").json()

    assert [v["version"] for v in versions] == [3, 2, 1]
    assert [v["live"] for v in versions] == [True, False, False]
    keys = ("created_by", "source", "proposal_id", "change_id")
    assert {k: versions[0][k] for k in keys} == {"created_by": "noa", "source": "manual", "proposal_id": None, "change_id": None}
    assert {k: versions[1][k] for k in keys} == {"created_by": "dana", "source": "proposal", "proposal_id": history, "change_id": "CHG-A"}
    assert versions[2]["source"] == "seed" and all(v["created_at"] for v in versions)
    assert client.get("/api/articles/kb-999/versions").status_code == 404


def test_ui_29_a_version_shows_its_content_and_what_changed_from_the_one_before(client: TestClient, history: int) -> None:
    v2 = client.get("/api/articles/kb-001/versions/2").json()
    assert {k: v2[k] for k in V2} == V2
    assert v2["diff"] == jsonable_encoder(diff_lines(V1["body"], V2["body"]))
    assert v2["changed_fields"] == [] and v2["change_id"] == "CHG-A"

    v3 = client.get("/api/articles/kb-001/versions/3").json()
    assert v3["changed_fields"] == ["title"] and all(line["kind"] == "same" for line in v3["diff"])

    v1 = client.get("/api/articles/kb-001/versions/1").json()
    assert {k: v1[k] for k in V1} == V1 and v1["diff"] == [] and v1["changed_fields"] == []
    assert client.get("/api/articles/kb-001/versions/9").status_code == 404
    assert client.get("/api/articles/kb-999/versions/1").status_code == 404


# ---------------------------------------------------------------------------
# History (U-22)


def at(day: int) -> str:
    return f"2026-12-{day:02d} 12:00:00+00"


def test_ui_33_the_history_lists_finished_changes_newest_first(db: psycopg.Connection[DictRow], client: TestClient) -> None:
    add_change(db, "CHG-H1", "processed", 1)
    edited = add_proposal(db, "CHG-H1", "update", "kb-001", status="accepted")
    plain = add_proposal(db, "CHG-H1", "update", "kb-002", status="accepted")
    rejected = add_proposal(db, "CHG-H1", "update", "kb-003", status="rejected")
    for proposal, day in ((edited, 5), (plain, 4), (rejected, 3)):
        db.execute("UPDATE proposals SET decided_by = 'dana', decided_at = %s WHERE id = %s", (at(day), proposal))
    db.execute("UPDATE proposals SET final_article = %s WHERE id = %s", (Jsonb(EDITED), edited))
    add_change(db, "CHG-H2", "processed", 2)  # no proposals
    add_change(db, "CHG-H3", "not_relevant", 3)
    db.execute("UPDATE changes SET closed_by = 'noa', closed_at = %s, closed_reason = 'already fixed' WHERE id = 'CHG-H3'", (at(3),))
    db.execute("UPDATE changes SET processed_at = %s WHERE id = 'CHG-H1'", (at(1),))
    db.execute("UPDATE changes SET processed_at = %s WHERE id = 'CHG-H2'", (at(6),))
    add_change(db, "CHG-H4", "processed", 4)
    add_proposal(db, "CHG-H4", "update", "kb-001")  # still pending: in the queue, not the history
    add_change(db, "CHG-H5", "blocked", 5)
    add_change(db, "CHG-H6", "failed", 6)
    db.commit()

    history = client.get("/api/history").json()

    assert [h["id"] for h in history] == ["CHG-H2", "CHG-H1", "CHG-H3"]
    counts = ("status", "accepted", "edited", "rejected", "outdated")
    assert {k: history[0][k] for k in counts} == {"status": "processed", "accepted": 0, "edited": 0, "rejected": 0, "outdated": 0}
    assert {k: history[1][k] for k in counts} == {"status": "processed", "accepted": 2, "edited": 1, "rejected": 1, "outdated": 0}
    assert history[1]["finished_at"].startswith("2026-12-05")
    assert {k: history[2][k] for k in ("status", "closed_by", "closed_reason")} == {
        "status": "not_relevant", "closed_by": "noa", "closed_reason": "already fixed",
    }
    assert history[0]["title"] == "title CHG-H2" and history[0]["source"] == "channel"


def test_ui_34_a_change_moves_from_the_queue_to_the_history_with_its_last_decision(
    db: psycopg.Connection[DictRow], client: TestClient
) -> None:
    add_change(db, "CHG-A", "processed", 1)
    proposal = add_proposal(db, "CHG-A", "update", "kb-001")
    assert [c["id"] for c in client.get("/api/queue").json()["changes"]] == ["CHG-A"]
    assert client.get("/api/history").json() == []

    client.post(f"/api/proposals/{proposal}/reject", json={"who": "dana", "reason": "wrong plan"})

    assert client.get("/api/queue").json()["changes"] == []
    history = client.get("/api/history").json()
    assert [(h["id"], h["rejected"]) for h in history] == [("CHG-A", 1)]
