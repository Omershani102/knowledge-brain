# Maintenance (write side)

- **Owns:** loading the articles, receiving changes (the channel and the manual form), finding affected articles and drafting proposals, blocking, review, manual edits and archive, versions, and what the screens read (`screens.py`). Spec: `spec.md` here (M-1 to M-29, T-1 to T-8). Learning has its own folder, `learning/`.
- **Code,** in the order of the flow (a change arrives → the system proposes → a person decides):
  - `articles.py`: what an article is (content, categories, the text it is embedded from) and the initial load.
  - `changes.py`: a change arriving: record and claim, the manual form, the mock release-notes channel and the job that polls it.
  - `proposals/`: `process.py` runs a change end to end (search → decide → draft → save); `candidates.py` is the search; `decide.py` and `draft.py` are the two model calls and their checks; `prompts.py` their prompts.
  - `review.py`: the only way content goes live (accept, reject, manual edit, archive).
  - `screens.py`: every read the screens need; writes nothing.
  - `learning/`: lessons from the reviewer's feedback.
- **Rules that hold:** the model only proposes; nothing goes live without an accept or a manual edit; a change is processed once; an article never has two pending proposals (M-26); a failed call is a state with a fixed message, never a crash.
- **Imports:** only `knowledge_brain.core`, never `support_agent` (`tests/test_boundaries.py`).
- **Tests:** `uv run pytest tests/maintenance` (fake model and embedder, free). The checks in `evals/` (`retrieval_check.py` free; `decision_check.py`, `draft_compare.py`, `new_article_check.py` call the real model).
