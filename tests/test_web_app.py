"""The web app starts, runs the initial load, and reports its state."""

from pathlib import Path

import psycopg
from fake_services import FakeEmbedder
from fastapi.testclient import TestClient
from psycopg.rows import DictRow

from knowledge_brain.app.web_app import create_app

ARTICLES_PATH = Path(__file__).parent.parent / "data" / "taskflow-kb-articles.json"


def test_app_startup_loads_articles_and_health_reports_them(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    app = create_app(database_url=test_db_url, embedder=FakeEmbedder(), articles_path=ARTICLES_PATH, listen_to_channel=False)

    # `with` runs the app's startup (lifespan) and its shutdown at the end.
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"live_articles": 30}
