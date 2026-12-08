# Learning from feedback

- **Owns:** turning a reviewer's reject reason or edit lesson into a short lesson, keeping one current lesson per topic (the newest wins), and giving every active lesson to the model when proposals are made (part D of the brief). Spec: `spec.md` here (M-19, M-20, M-36 to M-44).
- **Code:** `lessons.py` (the table, the prompt section, `learn`, and the write-lesson model call with its checks), `prompts.py` (the write-lesson prompt). The table is in `core/schema.sql`; the endpoints in `app/api.py`; the screens in `web/src/pages/LessonsPage.tsx` and `web/src/components/ProposalCard.tsx`.
- **Rules that hold:** a lesson shapes proposals only, never live content; the model only answers add, replace, none or skip, and code saves; a replaced or deleted lesson is kept but never reaches the prompt; learning never blocks the reject or accept (M-44).
- **Tests:** `uv run pytest tests/maintenance/learning tests/app/test_lessons_api.py` (fake model, free). The evals `evals/lesson_check.py` and `evals/lesson_effect_check.py` call the real model.
