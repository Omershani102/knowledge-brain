# Maintenance (write side)

- **Owns:** loading the articles, receiving changes (the channel and the manual form), finding affected articles and drafting proposals, blocking, review, manual edits and archive, versions, and what the screens read (`screens.py`). Spec: `spec.md` here (M-1 to M-35, T-1 to T-8). Learning has its own folder, `learning/`.
- **Rules that hold:** the model only proposes; nothing goes live without an accept or a manual edit; a change is processed once; an article never has two pending proposals (M-26); a failed call is a state with a fixed message, never a crash.
- **Imports:** only `knowledge_brain.core`, never `support_agent` (`tests/test_boundaries.py`).
- **Tests:** `uv run pytest tests/maintenance` (fake model and embedder, free). Evals in `evals/` call the real model: ask first.
