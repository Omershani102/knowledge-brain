# Learning from feedback

- **Owns:** turning a reviewer's reject reason or edit lesson into a short lesson, keeping one current lesson per topic (the newest wins), and giving every active lesson to the model when proposals are made (part D of the brief). Spec: `spec.md` here (M-36 to M-44, D-38).
- **Code:** `lessons.py` (the table, the prompt section, `learn`), `write_lesson.py` (the model call and its checks), `prompts.py` (the write-lesson prompt). The table is in `core/schema.sql`; the endpoints in `app/api.py`; the screens in `web/src/pages/LessonsPage.tsx` and `ProposalCard.tsx`.
- **Status:** built and tested, stage 7 (2026-12-08).
- **Rules that hold:** a lesson shapes proposals only, never live content; the model only answers add, replace, none or skip, and code saves; a replaced or deleted lesson is kept but never reaches the prompt; learning never blocks the reject or accept (M-44).
- **Tests:** `uv run pytest tests/maintenance/test_lessons.py tests/app/test_lessons_api.py` (fake model, free). A real-model run costs money: ask first.
- **Sources behind the design:** `docs/design.md`, D-38 (and D-30, which it supersedes).
