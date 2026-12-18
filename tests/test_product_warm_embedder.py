"""GCP product: a local query encoder is loaded at instance start-up; nothing else is called."""

from sarag.app.pg_rag import warm_embedder
from sarag.pipeline.embedding import HashingEmbedder, LocalModelEmbedder


class _Local(LocalModelEmbedder):
    def __init__(self) -> None:  # no model, no config: only the warm-up call is observed
        self.calls: list[str] = []

    def embed_query(self, text: str) -> list[float]:
        self.calls.append(text)
        return [1.0]


class _Remote:
    remote = True

    def embed_query(self, text: str) -> list[float]:  # pragma: no cover - must not be called
        raise AssertionError("a remote embedder must not be called at start-up")


def test_local_encoder_is_warmed_once() -> None:
    local = _Local()
    assert warm_embedder(local) is True
    assert local.calls == ["warm-up"]


def test_other_embedders_are_left_alone() -> None:
    assert warm_embedder(_Remote()) is False
    assert warm_embedder(HashingEmbedder.__new__(HashingEmbedder)) is False
