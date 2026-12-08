"""The write-lesson model call and the checks on its answer (learning/spec.md LT-6, M-37 to M-40).

One call per reviewer's reason or lesson: the model sees every active lesson and answers
add, replace, none or skip, with the lesson's text. It only answers; lessons.py saves.
Code checks what code can decide before anything is saved: the length, and that every
lesson it wants to replace is one it was shown.
"""

from typing import Literal

from pydantic import BaseModel

from knowledge_brain.core.model_client import ModelClient
from knowledge_brain.maintenance.learning.prompts import build_write_lesson_system_prompt, build_write_lesson_user_prompt

MAX_LESSON_CHARS = 300  # M-38; the table's CHECK holds the same limit

Source = Literal["reject", "edit"]


class WriteLessonAnswer(BaseModel):
    # Field order is the order the model writes them: the reason before the label.
    reason: str
    action: Literal["add", "replace", "none", "skip"]
    text: str
    replaces: list[int]


class LessonError(Exception):
    """The model's answer has the right shape but breaks a rule code can check."""


def write_lesson(
    model: ModelClient,
    active: list[tuple[int, str]],
    proposal_kind: str,
    article_title: str,
    proposal_reason: str,
    change_title: str,
    change_description: str,
    source: Source,
    text: str,
    change_id: str | None = None,
    step: str = "write_lesson",
) -> WriteLessonAnswer:
    """Ask the model, then check the answer. Raises ModelError or LessonError.

    `active` holds (id, text) of every active lesson, oldest first. `step` labels the call in
    model_calls, so eval runs can be told apart from the app's.
    """
    prompt = build_write_lesson_user_prompt(
        active, proposal_kind, article_title, proposal_reason, change_title, change_description, source, text
    )
    answer = model.ask(
        step=step,
        system=build_write_lesson_system_prompt(),
        prompt=prompt,
        output_type=WriteLessonAnswer,
        change_id=change_id,
    )
    check_answer(answer, {lesson_id for lesson_id, _ in active}, source)
    return answer.model_copy(update={"text": answer.text.strip()})


def check_answer(answer: WriteLessonAnswer, active_ids: set[int], source: Source) -> None:
    """Raise LessonError on the first rule the answer breaks."""
    if answer.action in ("add", "replace"):
        length = len(answer.text.strip())
        if not 1 <= length <= MAX_LESSON_CHARS:
            raise LessonError(f"lesson text is {length} characters, expected 1-{MAX_LESSON_CHARS}")
    if answer.action == "replace":
        if not answer.replaces:
            raise LessonError("replace without the lessons it replaces")
        if unknown := sorted(set(answer.replaces) - active_ids):
            raise LessonError(f"replaces lessons that aren't active: {unknown}")
    elif answer.replaces:
        raise LessonError(f"{answer.action} with lessons to replace")
    if answer.action == "skip" and source == "edit":
        # M-37: the reviewer wrote it as a lesson on purpose.
        raise LessonError("skip for a lesson the reviewer wrote")
