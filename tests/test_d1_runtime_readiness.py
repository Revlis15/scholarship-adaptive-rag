"""D1 runtime remediation: start-up readiness of the served index and query encoder.

/ready answers 200 only after the preload (index open + query encoder loaded) succeeded; while it
runs it answers 503 ``loading``, after the last failed attempt 503 ``failed`` for good. The query
encoder is created once per process even when several threads ask for it at the same time.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sarag.app import http as http_mod
from sarag.app.generation import GroundedGenerator
from sarag.app.http import ApiSettings, Readiness, _preload, create_app
from sarag.app.replay import InMemoryReplayStore
from sarag.domain.answer.llm import ExtractiveTestLLM
from sarag.pipeline import embedding as embedding_mod

KEY = b"k" * 32
TESTER = "chat@bff.internal"


class FakeRag:
    def __init__(self, *, fail: int = 0, gate: threading.Event | None = None) -> None:
        self.fail, self.gate, self.warm_calls = fail, gate, 0

    def warm(self) -> None:
        self.warm_calls += 1
        if self.gate is not None:
            self.gate.wait(5)
        if self.warm_calls <= self.fail:
            raise RuntimeError("could not connect to postgresql://user:secret@db/x")

    def meta(self) -> dict[str, Any]:
        return {"backend": "postgres"}


def _wait(readiness: Readiness, state: str) -> None:
    deadline = time.monotonic() + 5
    while readiness.state != state and time.monotonic() < deadline:
        time.sleep(0.01)
    assert readiness.state == state


def _client(rag: FakeRag, readiness: Readiness) -> TestClient:
    api = ApiSettings(
        demo_enabled=True, assertion_key=KEY.decode(), testers=(TESTER,), rag_backend="postgres"
    )
    app = create_app(
        api,
        pg=rag,
        generator=GroundedGenerator(ExtractiveTestLLM()),
        replay=InMemoryReplayStore(),
        readiness=readiness,  # type: ignore[arg-type]
    )
    return TestClient(app)


def test_ready_is_503_while_loading_and_200_after() -> None:
    gate = threading.Event()
    rag = FakeRag(gate=gate)
    readiness = _preload(rag)  # type: ignore[arg-type]
    client = _client(rag, readiness)
    for path in ("/ready", "/readyz"):
        r = client.get(path)
        assert r.status_code == 503 and r.json()["ready"] is False
        assert r.json()["state"] == "loading"
    assert client.get("/health").status_code == 200  # liveness is not readiness
    gate.set()
    _wait(readiness, "ready")
    r = client.get("/ready")
    assert r.status_code == 200 and r.json()["ready"] is True
    assert rag.warm_calls == 1 and readiness.attempts == 1 and readiness.seconds is not None


def test_transient_failure_is_retried_then_ready() -> None:
    sleeps: list[float] = []
    rag = FakeRag(fail=2)
    readiness = _preload(rag, sleep=sleeps.append)  # type: ignore[arg-type]
    _wait(readiness, "ready")
    assert rag.warm_calls == 3 and readiness.attempts == 3
    assert sleeps == [2.0, 4.0]


def test_persistent_failure_is_never_ready_and_logs_no_detail(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING, logger="sarag.http")
    rag = FakeRag(fail=99)
    readiness = _preload(rag, sleep=lambda _: None)  # type: ignore[arg-type]
    _wait(readiness, "failed")
    assert rag.warm_calls == http_mod.PRELOAD_ATTEMPTS
    r = _client(rag, readiness).get("/ready")
    assert r.status_code == 503 and r.json()["state"] == "failed"
    assert "secret" not in caplog.text and "postgresql" not in caplog.text
    assert "RuntimeError" in caplog.text


def test_query_encoder_is_created_once_under_concurrent_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[int] = []

    class SlowModel:
        def __init__(self, *a: Any, **k: Any) -> None:
            created.append(1)
            time.sleep(0.2)

        def embed(self, texts: list[str]) -> list[list[float]]:
            return [[1.0, 0.0, 0.0] for _ in texts]

    monkeypatch.setattr(embedding_mod, "SentenceTransformerEmbedder", SlowModel)
    config = embedding_mod.EmbeddingConfig(
        provider="sentence_transformers",
        model_id="BAAI/bge-m3",
        revision="0" * 40,
        dimension=3,
        max_seq_length=512,
    )
    embedder = embedding_mod.LocalModelEmbedder(config)
    threads = [threading.Thread(target=embedder.embed_query, args=("q",)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert created == [1]


def test_prefetch_reads_every_segment_and_skips_what_is_missing(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(http_mod, "PREFETCH_SEGMENT", 4)
    lib = tmp_path / "lib"
    (lib / "pkg").mkdir(parents=True)
    (lib / "pkg" / "a.py").write_bytes(b"x" * 10)  # 3 segments
    (lib / "b.so").write_bytes(b"")  # empty file: 1 task
    weights = tmp_path / "model.safetensors"
    weights.write_bytes(b"y" * 9)  # 3 segments
    done = http_mod._prefetch([str(lib), str(weights), str(tmp_path / "missing")], workers=3)
    assert done.wait(5)
    assert http_mod._prefetch([]).is_set()


def test_preload_prefetches_configured_paths_without_waiting(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[list[str]] = []
    monkeypatch.setattr(http_mod, "_prefetch", lambda roots: seen.append(roots))
    monkeypatch.setenv(
        "SARAG_PRELOAD_PREFETCH", os.pathsep.join([f"{tmp_path}/a", f"{tmp_path}/b"])
    )
    readiness = _preload(FakeRag())  # type: ignore[arg-type]
    _wait(readiness, "ready")
    assert seen == [[f"{tmp_path}/a", f"{tmp_path}/b"]]
