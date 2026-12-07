"""The web app: startup work, and the HTTP endpoints of the later pieces.

create_app takes its dependencies as arguments, so tests can pass the test database
and a fake embedder instead of the real ones.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI

from knowledge_brain.core.config import get_settings
from knowledge_brain.core.db import connect, init_db
from knowledge_brain.core.embedder import Embedder, build_embedder
from knowledge_brain.maintenance.channel_listener import ChannelListener, fetch_from_url
from knowledge_brain.maintenance.load_articles import load_articles_if_empty
from knowledge_brain.maintenance.process_change import process_received_changes
from knowledge_brain.maintenance.release_notes_channel import read_release_notes_file, published_so_far
from knowledge_brain.maintenance.receive_changes import ManualChangeForm, ProductChange, save_manual_change
from knowledge_brain.core.model_client import ModelClient, build_model_client

log = logging.getLogger("knowledge_brain")


def prepare_database(database_url: str | None, embedder: Embedder, articles_path: Path) -> None:
    """Create the schema and load the articles if the store is empty (T-7)."""
    init_db(database_url)
    with connect(database_url) as conn:
        loaded = load_articles_if_empty(conn, embedder, articles_path)
    if loaded:
        log.info("Loaded %d articles.", loaded)
    else:
        log.info("Articles already loaded; nothing to do.")


def create_app(
    database_url: str | None = None,
    embedder: Embedder | None = None,
    articles_path: Path | None = None,
    changes_path: Path | None = None,
    listen_to_channel: bool = True,
    model: ModelClient | None = None,
) -> FastAPI:
    settings = get_settings()
    path = articles_path or Path(settings.articles_path)
    release_notes = read_release_notes_file(changes_path or Path(settings.changes_path))
    # The mock channel's clock starts with the app (T-6).
    channel_started_at = datetime.now(UTC)

    # lifespan: code before `yield` runs once when the server starts, code after it once
    # when it stops. Like a `with` block around the server's whole life.
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            the_embedder = embedder or build_embedder()
            prepare_database(database_url, the_embedder, path)
        except Exception as exc:
            # Type only: driver and SDK messages can carry hosts or URLs.
            log.error("Startup failed (%s). Check that the database is up and the keys in .env are set.", type(exc).__name__)
            raise
        # Tests turn the listener off and call check_channel_once themselves, so nothing runs behind their back.
        listener = None
        if listen_to_channel:
            the_model = model or build_model_client()
            listener = ChannelListener(
                database_url,
                fetch_from_url(settings.release_notes_url),
                settings.channel_check_seconds,
                process=lambda: process_received_changes(database_url, the_embedder, the_model),
            )
            listener.start()
        yield
        if listener is not None:
            listener.stop()

    app = FastAPI(title="Knowledge Brain", lifespan=lifespan)

    @app.get("/release-notes")
    def release_notes_channel() -> list[ProductChange]:
        """The mock release-notes channel: the changes published so far, one more every interval."""
        return published_so_far(release_notes, channel_started_at, datetime.now(UTC), settings.release_notes_interval_seconds)

    @app.post("/changes", status_code=201)
    def submit_manual_change(form: ManualChangeForm) -> ProductChange:
        """A change described by a person (M-4). FastAPI checks the form against
        ManualChangeForm first and answers 422, naming the missing field, if it doesn't fit."""
        with connect(database_url) as conn:
            return save_manual_change(conn, form)

    @app.get("/health")
    def health() -> dict[str, int]:
        """Lets Docker and the reviewer check the app is up and how many articles are live."""
        with connect(database_url) as conn:
            row = conn.execute("SELECT count(*) AS n FROM live_articles").fetchone()
        return {"live_articles": row["n"] if row else 0}

    return app
