"""Stand-ins for paid services, so code tests cost nothing and always give the same result."""

import hashlib

from knowledge_brain.core.embedder import InputType

DIMENSIONS = 1024


class FakeEmbedder:
    """Returns a fixed vector per text (same text, same vector), or fails on purpose."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[list[str]] = []

    def embed(
        self, texts: list[str], input_type: InputType, *, step: str, change_id: str | None = None
    ) -> list[list[float]]:
        self.calls.append(texts)
        if self.fail:
            raise RuntimeError("fake embedder failure")
        return [_vector_for(text) for text in texts]


def _vector_for(text: str) -> list[float]:
    # A one-hot vector picked by a hash of the text: deterministic and cheap.
    index = int(hashlib.sha256(text.encode()).hexdigest(), 16) % DIMENSIONS
    vector = [0.0] * DIMENSIONS
    vector[index] = 1.0
    return vector


class FakeModel:
    """Returns the answers it was given, in order, or fails on purpose at a chosen call."""

    def __init__(self, answers: list[object], fail_on_call: int | None = None) -> None:
        self.answers = list(answers)
        self.fail_on_call = fail_on_call
        self.prompts: list[str] = []
        self.systems: list[str] = []  # the system prompt of each call, to check what reached it
        self.steps: list[str] = []

    def ask(self, *, step: str, system: str, prompt: str, output_type: type, change_id: str | None = None) -> object:
        from knowledge_brain.core.model_client import ModelError

        self.prompts.append(prompt)
        self.systems.append(system)
        self.steps.append(step)
        if self.fail_on_call is not None and len(self.prompts) == self.fail_on_call:
            raise ModelError("fake model failure")
        return self.answers.pop(0)
