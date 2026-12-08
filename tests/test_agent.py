"""Tests Ans-1 to Ans-10 from support_agent/spec.md. A fake model and a fake embedder, so free."""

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


def test_ans_2_not_covered_declines_and_records_gap(db: psycopg.Connection[DictRow], test_db_url: str) -> None:
    add_article(db, "kb-006", "Status columns", BODY)

    reply = ask(test_db_url, FakeModel([NOT_COVERED]))

    assert reply.kind == "declined" and reply.text == DECLINED and reply.gap_reason == "not_covered"
    [gap] = list_gaps(db)
    assert gap.question == QUESTION and gap.reason == "not_covered"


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
    [gap] = list_gaps(db)
    assert gap.reason == "not_verified"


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
    assert [g.reason for g in list_gaps(db)] == ["not_covered"]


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
