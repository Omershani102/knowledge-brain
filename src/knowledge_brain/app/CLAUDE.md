# Screens and endpoints

- **Owns:** every screen of the app, for the enablement team (review queue, history, change pages, library, article pages with their versions, editor, manual change form, gaps, lessons) and the support agent (the ask conversation), and the HTTP endpoints they call. Spec: `spec.md` here.
- **Code:** `api.py` (the `/api` routes), `web_app.py` (startup, the mock channel, serving the built screens, and the entry point), and the React front in `web/`. The only package that may import both sides.
- **Rules that hold:** a thin front: the server returns data ready to show and every rule stays in Python, so `app/` holds no SQL and no business rule (test UI-27); the queue is home and the only screen that refreshes itself; a failed operation shows a fixed message, never internal details.
- **Tests:** `uv run pytest tests/app/` (fake model, free); the full loop in a real browser: `uv run pytest -m e2e` (needs `npm run build` in `web/` and `uv run playwright install chromium`). While writing screens, run `npm run dev` in `web/` with `uvicorn --reload`.
