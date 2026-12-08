"""Answer check: the support agent on the 15 hand-written questions (src/knowledge_brain/support_agent/spec.md A-7).

Real search and the real model, through the same answer_question the app calls. Graded by
code; a person reads every failure before it is counted (root CLAUDE.md):
- outcome: answered or declined, as expected;
- for answered: every must_include pattern is in the answer, no must_not_include pattern is,
  at least one cited article is in answer_in, and every need_all article is cited;
- every shown answer has passed the quote check by construction (agent.verify).

A changed question has two expectations: `before` while a live article still has the old text
(`before_while`), and the top-level one once its change is accepted. So the same 15 questions
pass on a fresh install and after every change is accepted, and the report says which was used.
Prints the live version of each expected article, so a run on another knowledge-base state
is visible. Gaps the run records are deleted at the end, so the team's gap list isn't filled
with eval questions. Costs money: about 15 to 30 Haiku calls. Ask first.
    uv run python evals/answer_check.py
"""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from knowledge_brain.core.config import get_settings
from knowledge_brain.core.db import connect
from knowledge_brain.core.models import build_embedder, build_model_client
from knowledge_brain.support_agent.agent import Reply, answer_question

from common import write_report

EVALS = Path(__file__).parent
STEP = "eval_answer"


def main() -> None:
    questions: list[dict[str, Any]] = json.loads((EVALS / "support_questions.json").read_text(encoding="utf-8"))["questions"]
    url = get_settings().database_url.get_secret_value()
    embedder, model = build_embedder(), build_model_client()
    started = datetime.now(UTC)
    lines = ["Answer check: the support agent on the 15 questions", ""]
    passed = 0
    with connect(url) as conn:
        live_text = "\n".join(r["body"] for r in conn.execute("SELECT body FROM live_articles"))

    for q in questions:
        expected, state = expectation(q, live_text)
        reply = answer_question(url, embedder, model, q["question"], datetime.now(UTC).date(), step_prefix=STEP)
        problems = grade(expected, reply)
        passed += not problems
        lines.append(f"== {q['id']} ({q['kind']}{state}) {'PASS' if not problems else 'FAIL'}: {q['question']}")
        lines.append(f"   reply: {reply.kind}" + (f" ({reply.gap_reason})" if reply.gap_reason else ""))
        if reply.kind == "answered":
            lines.append(f"   answer: {reply.text}")
            lines += [f"   [{s.number}] {s.article_id}: \"{s.quote}\"" for s in reply.sources]
        lines += [f"   problem: {p}" for p in problems]
        lines.append("")

    with connect(url) as conn:
        calls = conn.execute(
            "SELECT step, count(*) AS n, sum(cost_usd) AS cost, avg(latency_ms) AS latency, count(*) FILTER (WHERE NOT ok) AS failed"
            " FROM model_calls WHERE step LIKE %s AND created_at >= %s GROUP BY step ORDER BY step",
            (f"{STEP}%", started),
        ).fetchall()
        expected = sorted({a for q in questions for a in q["answer_in"]})
        versions = conn.execute(
            "SELECT id, version FROM live_articles WHERE id = ANY(%s) ORDER BY id", (expected,)
        ).fetchall()
        with conn.transaction():
            conn.execute("DELETE FROM gaps WHERE asked_at >= %s", (started,))

    lines.append(f"== summary: {passed}/{len(questions)} pass ==")
    for c in calls:
        lines.append(f"{c['step']}: {c['n']} calls, {c['failed']} failed, ${float(c['cost'] or 0):.4f}, avg {float(c['latency']):.0f} ms")
    lines.append("live versions: " + ", ".join(f"{v['id']} v{v['version']}" for v in versions))
    report = "\n".join(lines)
    print(report)
    write_report("answer_check.txt", report)


def expectation(q: dict[str, Any], live_text: str) -> tuple[dict[str, Any], str]:
    """The expectation for the knowledge base as it is now: `before` while the old text is still live."""
    if "before_while" not in q:
        return q, ""
    if re.search(q["before_while"], live_text):
        return {**q, **q["before"]}, ", before its change"
    return q, ", after its change"


def grade(q: dict[str, Any], reply: Reply) -> list[str]:
    """What code can decide; meaning is left to the person reading the failures."""
    expected = q["outcome"]
    if reply.kind == "failed":
        return ["the call failed"]
    if reply.kind == "chat":
        return ["took a product question for small talk"]
    if expected == "answered_or_declined" and reply.kind == "declined":
        return []
    if expected == "declined":
        return [] if reply.kind == "declined" else ["answered a question the articles don't cover"]
    if reply.kind != "answered":
        return [f"declined ({reply.gap_reason}) a question the articles answer"]
    problems = [f"missing {p!r}" for p in q["must_include"] if not re.search(p, reply.text, re.IGNORECASE)]
    problems += [f"contains {p!r}" for p in q["must_not_include"] if re.search(p, reply.text, re.IGNORECASE)]
    cited = {s.article_id for s in reply.sources}
    if not cited & set(q["answer_in"]):
        problems.append(f"cites none of {q['answer_in']}")
    problems += [f"doesn't cite {a}" for a in q.get("need_all", []) if a not in cited]
    return problems


if __name__ == "__main__":
    main()
