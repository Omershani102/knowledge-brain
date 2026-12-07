"""Stand-ins for paid services, so code tests cost nothing and always give the same result."""

import hashlib

from knowledge_brain.embedder import InputType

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
