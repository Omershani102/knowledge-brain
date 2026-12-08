"""Loop-1: the whole loop through the screens, in a real browser (app/spec.md Loop-1).

A change is sent on the New change screen, its proposal appears in the queue, the reviewer
accepts it, and the ask screen answers from the new version. The app runs for real (uvicorn on
a free port) on the test database, with a fake model and embedder, so it costs nothing.

Marked e2e: the normal `uv run pytest` skips it; run it with `uv run pytest -m e2e`. It needs
the built screens (`npm run build` in web/) and Chromium (`uv run playwright install chromium`).
"""

import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
import uvicorn
from fake_services import FakeEmbedder, FakeModel
from playwright.sync_api import Page, expect
from psycopg.rows import DictRow
from test_ui_api import FORM, articles_file, processing_answers  # noqa: F401  (articles_file is a fixture)

from knowledge_brain.app.web_app import create_app
from knowledge_brain.support_agent.agent import AnswerDraft, Citation

pytestmark = pytest.mark.e2e

WEB_DIST = Path(__file__).parents[2] / "web" / "dist"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def app_url(db: psycopg.Connection[DictRow], test_db_url: str, articles_file: Path) -> Iterator[str]:  # noqa: F811
    if not (WEB_DIST / "index.html").is_file():
        pytest.skip("No built screens: run `npm run build` in web/ first.")
    # The model's answers in the order the loop asks for them: decide and draft while the change
    # is processed, then one answer on the ask screen (a first question has no rewrite call).
    model = FakeModel([
        *processing_answers(),
        AnswerDraft(
            citations=[Citation(article_id="kb-001", quote="Standard:** 1,000 actions per month.")],
            answer="Standard gets 1,000 actions per month [1].", reason="r", status="answered",
        ),
    ])
    app = create_app(
        database_url=test_db_url, embedder=FakeEmbedder(), articles_path=articles_file,
        listen_to_channel=False, model=model, web_dist=WEB_DIST,
    )
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    # A thread, not a process: the server shares this test's fake model and database setup.
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("the app did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def test_loop_1_a_change_goes_from_the_form_to_an_answer(page: Page, app_url: str) -> None:
    # 1. Set the name; send a change through the New change screen (U-2, U-14).
    page.goto(f"{app_url}/new-change")
    page.get_by_label("Your name").fill("Dana")
    page.get_by_label("Title").fill(FORM["title"])
    page.get_by_label("Standard").check()
    page.get_by_label("Description").fill(FORM["description"])
    page.get_by_role("button", name="Send").click()

    # 2. Back on the queue, the change shows with its proposal, with no reload (U-3, U-4).
    expect(page).to_have_url(f"{app_url}/")
    row = page.get_by_role("link", name=FORM["title"])
    expect(row).to_contain_text("1 proposal waiting", timeout=10_000)

    # 3. Open it; the proposal shows its diff; accept (U-5, U-6, U-7).
    row.click()
    expect(page.locator(".diff-line.removed mark")).to_have_text("250")
    expect(page.locator(".diff-line.added mark")).to_have_text("1,000")
    page.get_by_role("button", name="Accept", exact=True).click()
    expect(page.get_by_text("Accepted by Dana")).to_be_visible()

    # 4. On the ask screen, ask about the change; the reply cites the article (U-16).
    page.get_by_role("link", name="Ask").click()
    page.get_by_placeholder("Type a question").fill("What is the automation limit on Standard?")
    page.get_by_role("button", name="Send").click()
    expect(page.get_by_text("Standard gets 1,000 actions per month")).to_be_visible()

    # 5. Follow the citation; the article page shows the new text and version 2 (U-13).
    page.get_by_role("link", name="kb-001: Automation limits").click()
    # The header line, not the "Version 2" link in the version list below it.
    expect(page.locator("p.muted", has_text="Version 2 ·")).to_be_visible()
    expect(page.locator(".markdown")).to_contain_text("1,000 actions per month")
