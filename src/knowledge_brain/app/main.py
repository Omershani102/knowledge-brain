"""Entry point: run the web app with uvicorn (`python -m knowledge_brain.app.main`)."""

import logging

import uvicorn


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # factory=True: uvicorn calls create_app() itself, so nothing is built at import time.
    # 0.0.0.0 so the server is reachable from outside the container, not only from inside it.
    uvicorn.run("knowledge_brain.app.web_app:create_app", factory=True, host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
