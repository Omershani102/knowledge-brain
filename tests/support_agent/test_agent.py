"""Tests Ans-1 to Ans-18 from src/knowledge_brain/support_agent/spec.md. A fake model and a fake embedder, so free."""

from datetime import date

import psycopg
from fake_services import FakeEmbedder, FakeModel
from psycopg.rows import DictRow

from knowledge_brain.core.live_articles import get_article, list_gaps
from knowledge_brain.support_agent.agent import (
    DECLINED,
    FAILED,
    AnswerDraft,
    Citation,
    Source,
    StandaloneQuestion,
    Turn,
    answer_question,
    verify,
)

TODAY = date(2026, 12, 7)
QUESTION = "How many labels can a Status column have?"
BODY = "A **Status** column can have up to 40 labels.\nEach label has a color."


def add_article(db: psycopg.Connection[DictRow], article_id: str, title: str, body: str, archived: bool = False) -> None:
    db.execute("INSERT INTO articles (id, live_version, archived) VALUES (%s, 1, %s)", (article_id, archived))
    vector = FakeEmbedder().embed([body], "document", step="test")[0]
    db.execute(
        "INSERT INTO article_versions (article_id, version, title, category, tags, body, embedding, created_by, source)"
        " VALUES (%s, 1, %s, 'Boards', '{}', %s, %s, 'test', 'seed')",
        (article_id, title, body, vector),
    )
    db.commit()


def answered(*citations: tuple[str, str], text: str = "A Status column can have up to 40 labels [1].") -> AnswerDraft:
    return AnswerDraft(
        citations=[Citation(article_id=a, quote=q) for a, q in citations], answer=text, reason="r", status="answered"
    )


NOT_COVERED = AnswerDraft(citations=[], answer="", reason="Nothing about it.", status="not_covered")
GOOD = answered(("kb-006", "A Status column can have up to 40 labels."))
BAD = answered(("kb-006", "A Status column can have up to 50 labels."))


def ask(test_db_url: str, model: FakeModel) -> object:
    return answer_question(test_db_url, FakeEmbedder(), model, QUESTION, TODAY)


def test_ans_1_valid_answer_shows_sources(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    model = FakeModel([GOOD])

    reply = ask(test_db_url, model)

    assert reply.kind == "answered" and reply.text == GOOD.answer
    assert reply.sources == [Source(1, "kb-006", "Status columns", "/articles/kb-006", GOOD.citations[0].quote)]
    assert len(model.prompts) == 1 and list_gaps(db) == []


def test_ans_2_not_covered_declines_and_offers_gap(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)

    reply = ask(test_db_url, FakeModel([NOT_COVERED]))

    assert reply.kind == "declined" and reply.text == DECLINED and reply.gap_reason == "not_covered"
    assert list_gaps(db) == []  # recorded only when the support agent says Yes


def test_ans_3_bad_quote_then_good_answers_after_retry(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    model = FakeModel([BAD, GOOD])

    reply = ask(test_db_url, model)

    assert reply.kind == "answered" and len(model.prompts) == 2
    assert "<previous_attempt>" in model.prompts[1] and "up to 50 labels" in model.prompts[1]
    assert list_gaps(db) == []


def test_ans_4_bad_twice_declines_not_verified(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    model = FakeModel([BAD, BAD, GOOD])

    reply = ask(test_db_url, model)

    assert reply.kind == "declined" and reply.gap_reason == "not_verified"
    assert len(model.prompts) == 2  # no third call
    assert list_gaps(db) == []


def test_ans_5_citing_an_article_not_given_is_invalid(db: psycopg.Connection[DictRow]) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    article = get_article(db, "kb-006")
    assert article is not None

    problems = verify(answered(("kb-999", "A Status column can have up to 40 labels.")), [article])

    assert any("kb-999" in p for p in problems)


def test_ans_6_marker_without_citation_is_invalid(db: psycopg.Connection[DictRow]) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    article = get_article(db, "kb-006")
    assert article is not None
    draft = answered(
        ("kb-006", "A Status column can have up to 40 labels."),
        ("kb-006", "Each label has a color."),
        text="Up to 40 labels [1], each with a color [2], and more [3].",
    )

    problems = verify(draft, [article])

    assert any("[3]" in p for p in problems)


def test_ans_7_markdown_spacing_and_case_differences_pass(db: psycopg.Connection[DictRow]) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    article = get_article(db, "kb-006")
    assert article is not None

    assert verify(answered(("kb-006", "a STATUS column  can have\nup to 40 labels.")), [article]) == []
    assert verify(answered(("kb-006", "A **Status** column can have up to 40 labels.")), [article]) == []


def test_ans_8_no_articles_declines_without_model_call(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    model = FakeModel([])

    reply = ask(test_db_url, model)

    assert reply.kind == "declined" and reply.gap_reason == "not_covered"
    assert model.prompts == []
    assert list_gaps(db) == []


def test_ans_9_model_failure_is_failed_without_gap(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)

    reply = ask(test_db_url, FakeModel([], fail_on_call=1))

    assert reply.kind == "failed" and reply.text == FAILED and reply.sources == []
    assert list_gaps(db) == []


def test_ans_9b_search_failure_is_failed(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)

    reply = answer_question(test_db_url, FakeEmbedder(fail=True), FakeModel([GOOD]), QUESTION, TODAY)

    assert reply.kind == "failed" and reply.text == FAILED and list_gaps(db) == []


def test_ans_10_archived_article_never_reaches_the_model(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    add_article(db, "kb-099", "Old status columns", "A Status column can have up to 20 labels.", archived=True)
    model = FakeModel([GOOD])

    ask(test_db_url, model)

    assert "kb-099" not in model.prompts[0] and "20 labels" not in model.prompts[0]
    assert "kb-006" in model.prompts[0]


FOLLOW_UP = "And how many can it have?"
HISTORY = [Turn("What is a Status column?", "EARLIER-ANSWER: a column of labels [1].")]


def test_ans_11_follow_up_is_rewritten_and_used(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    embedder = FakeEmbedder()
    model = FakeModel([StandaloneQuestion(question=QUESTION), GOOD])

    reply = answer_question(test_db_url, embedder, model, FOLLOW_UP, TODAY, history=HISTORY)

    assert "What is a Status column?" in model.prompts[0] and FOLLOW_UP in model.prompts[0]
    assert f"<question>\n{QUESTION}\n</question>" in model.prompts[1]
    assert embedder.calls == [[QUESTION]]  # search used the full question
    assert reply.kind == "answered" and reply.question == QUESTION


def test_ans_12_no_history_no_rewrite(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    model = FakeModel([GOOD])

    reply = ask(test_db_url, model)

    assert len(model.prompts) == 1 and reply.question == QUESTION


def test_ans_13_decline_carries_the_full_question(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    model = FakeModel([StandaloneQuestion(question=QUESTION), NOT_COVERED])

    reply = answer_question(test_db_url, FakeEmbedder(), model, FOLLOW_UP, TODAY, history=HISTORY)

    # The full question is what a Yes records as the gap.
    assert reply.kind == "declined" and reply.question == QUESTION


def test_ans_14_only_the_last_6_turns_reach_the_rewrite(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    history = [Turn(f"old question {n}?", f"reply {n}") for n in range(1, 9)]
    model = FakeModel([StandaloneQuestion(question=QUESTION), GOOD])

    answer_question(test_db_url, FakeEmbedder(), model, FOLLOW_UP, TODAY, history=history)

    assert "old question 1?" not in model.prompts[0] and "old question 2?" not in model.prompts[0]
    assert all(f"old question {n}?" in model.prompts[0] for n in range(3, 9))


def test_ans_15_rewrite_failure_is_failed(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    model = FakeModel([GOOD], fail_on_call=1)

    reply = answer_question(test_db_url, FakeEmbedder(), model, FOLLOW_UP, TODAY, history=HISTORY)

    assert reply.kind == "failed" and reply.text == FAILED
    assert len(model.prompts) == 1  # no answer call
    assert list_gaps(db) == []


def test_ans_16_earlier_answers_never_reach_the_answer_call(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    model = FakeModel([StandaloneQuestion(question=QUESTION), GOOD])

    answer_question(test_db_url, FakeEmbedder(), model, FOLLOW_UP, TODAY, history=HISTORY)

    assert "EARLIER-ANSWER" in model.prompts[0]
    assert "EARLIER-ANSWER" not in model.prompts[1] and "What is a Status column?" not in model.prompts[1]


CHAT = AnswerDraft(citations=[], answer="Hi! Ask me anything about TaskFlow.", reason="A greeting.", status="chat")


def test_ans_17_chat_is_a_reply_without_sources_or_gap(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    model = FakeModel([CHAT])

    reply = answer_question(test_db_url, FakeEmbedder(), model, "hi", TODAY)

    assert reply.kind == "chat" and reply.text == CHAT.answer
    assert reply.sources == [] and reply.gap_reason is None
    assert len(model.prompts) == 1 and list_gaps(db) == []


def test_ans_18_chat_with_a_citation_or_marker_is_invalid(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)
    article = get_article(db, "kb-006")
    assert article is not None
    cited = CHAT.model_copy(update={"citations": [Citation(article_id="kb-006", quote="A Status column can have up to 40 labels.")]})
    marked = CHAT.model_copy(update={"answer": "A Status column has 40 labels [1]."})
    empty = CHAT.model_copy(update={"answer": " "})

    assert verify(CHAT, [article]) == []
    assert verify(cited, [article]) and verify(marked, [article]) and verify(empty, [article])

    model = FakeModel([marked, marked])
    reply = answer_question(test_db_url, FakeEmbedder(), model, "hi", TODAY)
    assert reply.kind == "declined" and reply.gap_reason == "not_verified" and len(model.prompts) == 2
