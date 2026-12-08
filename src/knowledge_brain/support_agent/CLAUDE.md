# Support agent (read side)

- **Owns:** answering a support question in a conversation from the live articles, with exact quotes checked by code, or declining and offering the question as a gap (recorded only on Yes, through the app), or a short conversational reply to a message that is not a product question. Spec: `spec.md` here.
- **It is a workflow, not an agent loop:** for a follow-up, rewrite it as a full question (one model call) → search (code) → answer (one model call) → verify quotes (code, one retry) → reply or decline.
- **Imports:** only `knowledge_brain.core`; it reads articles only through `core/live_articles.py` (`tests/test_boundaries.py`).
- **Tests:** `uv run pytest tests/support_agent/` (fake model, free). The evals: `uv run python evals/answer_retrieval_check.py` (search only, free), `evals/answer_check.py` (the 15 questions, about $0.01) and `evals/conversation_check.py` (about $0.003).
