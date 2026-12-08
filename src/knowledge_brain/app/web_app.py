"""The web app: startup, the mock channel, the /api routes, the built screens, and the entry point.

create_app takes its dependencies as arguments, so tests pass the test database and fakes.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from knowledge_brain.app.api import build_api
from knowledge_brain.core.config import get_settings
from knowledge_brain.core.db import connect, init_db
from knowledge_brain.core.live_articles import count_live
from knowledge_brain.core.models import Embedder, ModelClient, build_embedder, build_model_client
from knowledge_brain.maintenance.articles import load_articles_if_empty
from knowledge_brain.maintenance.changes import ChannelListener, ProductChange, fetch_from_url, published_so_far, read_release_notes_file
from knowledge_brain.maintenance.proposals.process import fail_interrupted_changes, process_received_changes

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
    if interrupted := fail_interrupted_changes(database_url):
        log.info("%d change(s) were left processing by a stopped app; marked failed for retry.", interrupted)


def create_app(
    database_url: str | None = None,
    embedder: Embedder | None = None,
    articles_path: Path | None = None,
    changes_path: Path | None = None,
    listen_to_channel: bool = True,
    model: ModelClient | None = None,
    web_dist: Path | None = None,
) -> FastAPI:
    settings = get_settings()
    # The embedder is built at startup, the model on first use.
    services: dict[str, object] = {"embedder": embedder, "model": model}

    def get_embedder() -> Embedder:
        if services["embedder"] is None:
            services["embedder"] = build_embedder()
        return services["embedder"]  # type: ignore[return-value]

    def get_model() -> ModelClient:
        if services["model"] is None:
            services["model"] = build_model_client()
        return services["model"]  # type: ignore[return-value]

    path = articles_path or Path(settings.articles_path)
    release_notes = read_release_notes_file(changes_path or Path(settings.changes_path))
    # The mock channel's clock starts with the app (T-6).
    channel_started_at = datetime.now(UTC)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            the_embedder = get_embedder()
            prepare_database(database_url, the_embedder, path)
        except Exception as exc:
            # Type only: driver and SDK messages can carry hosts or URLs.
            log.error("Startup failed (%s). Check that the database is up and the keys in .env are set.", type(exc).__name__)
            raise
        # Tests turn the listener off and call check_channel_once themselves.
        listener = None
        if listen_to_channel:
            listener = ChannelListener(
                database_url,
                fetch_from_url(settings.release_notes_url),
                settings.channel_check_seconds,
                process=lambda: process_received_changes(database_url, the_embedder, get_model()),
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

    @app.get("/health")
    def health() -> dict[str, int]:
        """Lets Docker and the reviewer check the app is up and how many articles are live."""
        with connect(database_url) as conn:
            return {"live_articles": count_live(conn)}

    app.include_router(build_api(database_url, get_embedder, get_model))
    serve_screens(app, web_dist or Path(settings.web_dist_path))
    return app


def serve_screens(app: FastAPI, dist: Path) -> None:
    """Serve the built React app (UT-2). Registered last, so every route above wins.

    A browser address such as /articles/kb-024 is not a file: it gets index.html, and the
    React router shows the page. Without a build (tests, or the API alone) nothing is served.
    """
    if not (dist / "index.html").is_file():
        log.info("No built screens in %s; serving the API only.", dist)
        return
    root = dist.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def screen(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not found.")  # an unknown endpoint is a 404, not the app
        file = (root / path).resolve()
        # is_relative_to: a path like ../../.env must never leave the build folder.
        if path and file.is_file() and file.is_relative_to(root):
            if file.is_relative_to(root / "assets"):
                # The name holds a fingerprint of the content, so it never changes: keep it.
                return FileResponse(file, headers={"Cache-Control": "public, max-age=31536000, immutable"})
            return FileResponse(file)
        # Checked on every load, so a new build is picked up at once (UT-2).
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})


def main() -> None:
    """Entry point: run the web app with uvicorn (`python -m knowledge_brain.app.web_app`)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # factory=True: uvicorn calls create_app() itself, so nothing is built at import time.
    # 0.0.0.0 so the server is reachable from outside the container, not only from inside it.
    uvicorn.run("knowledge_brain.app.web_app:create_app", factory=True, host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
