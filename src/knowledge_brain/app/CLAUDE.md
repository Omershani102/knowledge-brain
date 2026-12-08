# Reviewer UI (the screens)

- **Owns:** every screen of the app, for the enablement team (review queue, history, change pages, library, article pages with their versions, editor, manual change form, gaps) and the support agent (the ask conversation), and the HTTP endpoints they call. Spec: `spec.md` here (U-1 to U-22; U-21 withdrawn).
- **Code:** this package (`api.py`, `web_app.py`) and the React front in `web/`. The only package that may import both sides (D-28). Screens call operations in `maintenance/` and `support_agent/`; they hold no business rules of their own.
- **Rules that hold:** the queue is home; only the home screen refreshes itself; a failed operation shows a fixed message, never internal details; learning (stage 7) gets a place but nothing is built for it here (U-18).
- **Front:** React + TypeScript + Vite in `web/`, a thin front: the server returns data ready to show, every rule stays in Python (D-33).
- **Status:** spec and tests approved; endpoints built (`api.py`; UI-1 to UI-29, UI-33 and UI-34 pass); screens built in `web/` (React); Loop-1 passes. Stage 6 done.
- **Tests:** `uv run pytest tests/app/` (fake model, free); the loop in a real browser: `uv run pytest -m e2e` (needs `npm run build` in `web/` and `uv run playwright install chromium`). While writing screens, run `npm run dev` in `web/` with `uvicorn --reload`, not the build (D-36).
