# Support agent (read side)

- **Owns:** answering one support question from the live articles, with exact quotes checked by code, or declining and recording a gap. Spec: `spec.md` here.
- **Code:** `src/knowledge_brain/support_agent/`. It imports only `knowledge_brain.core`; it reads articles only through `core/live_articles.py` (enforced by `tests/test_boundaries.py`).
- **It is a workflow, not an agent loop:** for a follow-up, rewrite it as a full question (one model call, D-31) → search (code) → answer (one model call) → verify quotes (code, one retry) → reply or decline.
- **Tests:** `uv run pytest tests/support_agent/` (fake model, free). The eval: `uv run python evals/answer_retrieval_check.py` (search only, free) `uv run python evals/answer_check.py` (about $0.01) and `uv run python evals/conversation_check.py` (about $0.003): ask before the paid ones.
