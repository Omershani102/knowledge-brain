# Support agent (read side)

- **Owns:** answering one support question from the live articles, with exact quotes checked by code, or declining and recording a gap. Spec: `spec.md` here.
- **Code:** `src/knowledge_brain/support_agent/`. It imports only `knowledge_brain.core`; it reads articles only through `core/live_articles.py` (enforced by `tests/test_boundaries.py`).
- **It is a workflow, not an agent loop:** search (code) → answer (one model call) → verify quotes (code, one retry) → reply or decline.
- **Tests:** `uv run pytest tests/test_agent.py` (fake model, free). The eval: `uv run python evals/answer_retrieval_check.py` (search only, free) and `uv run python evals/answer_check.py` (about $0.01: ask first).
