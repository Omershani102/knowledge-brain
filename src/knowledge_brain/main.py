"""The app's startup: create the schema, then load the articles if the store is empty.

Later stages add the feed job and the web screens here.
"""

import logging
import sys
from pathlib import Path

from knowledge_brain.config import get_settings
from knowledge_brain.db import connect, init_db
from knowledge_brain.embedder import build_embedder
from knowledge_brain.maintenance.load import load_articles

log = logging.getLogger("knowledge_brain")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    try:
        init_db()
        with connect() as conn:
            loaded = load_articles(conn, build_embedder(), Path(settings.articles_path))
            count = conn.execute("SELECT count(*) AS n FROM live_articles").fetchone()
    except Exception as exc:
        # Type only: messages from drivers or SDKs can carry hosts or URLs. Details of a
        # failed model call are already in model_calls.
        log.error("Startup failed (%s). Check that the database is up and the keys in .env are set.", type(exc).__name__)
        return 1

    if loaded:
        log.info("Loaded %d articles.", loaded)
    else:
        log.info("Articles already loaded; nothing to do.")
    log.info("Live articles: %d", count["n"] if count else 0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
