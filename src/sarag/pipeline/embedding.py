"""Embedding provider interface for the pipeline, with Gemini and local-model providers.

``TextEmbedder`` separates documents from queries because providers differ there
(gemini-embedding-001 uses a task type, gemini-embedding-2 and e5/BGE-style models use text
prefixes). Every vector is L2-normalised here, so cosine distance in pgvector is valid for
any dimension (gemini-embedding-001 returns unnormalised vectors below 3072 dimensions).

No provider is called in tests: the Gemini provider takes an injectable transport, and the
API key is read only by ``make_embedder`` from the environment it is given.
"""

from __future__ import annotations

import json
import math
import re
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from sarag.adapters.egress import fetch
from sarag.adapters.embeddings import SentenceTransformerEmbedder
from sarag.domain.retrieval.dense import HashingTestEmbedder
from sarag.pipeline.config import EmbeddingConfig

Transport = Callable[[urllib.request.Request, float], bytes]
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


class EmbeddingError(Exception):
    """A provider failure; the message never contains the key or the input text."""


class TextEmbedder(Protocol):
    config: EmbeddingConfig

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


def l2_normalise(vector: Sequence[float], dimension: int) -> list[float]:
    if len(vector) != dimension:
        raise EmbeddingError(f"embedding has {len(vector)} dimensions, the config pins {dimension}")
    values = [float(v) for v in vector]
    if not all(math.isfinite(v) for v in values):
        raise EmbeddingError("embedding contains a non-finite value")
    norm = math.sqrt(math.fsum(v * v for v in values))
    if norm == 0.0:
        raise EmbeddingError("embedding has zero norm")
    return [v / norm for v in values]


class _Batched:
    config: EmbeddingConfig

    def _raw(self, texts: list[str], task_type: str | None) -> list[list[float]]:
        raise NotImplementedError

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        out: list[list[float]] = []
        size = self.config.batch_size
        prefixed = [self.config.passage_prefix + t for t in texts]
        for start in range(0, len(prefixed), size):
            batch = prefixed[start : start + size]
            vectors = self._raw(batch, self.config.document_task_type)
            if len(vectors) != len(batch):
                raise EmbeddingError("provider returned a different number of vectors")
            out.extend(l2_normalise(v, self.config.dimension) for v in vectors)
        return out

    def embed_query(self, text: str) -> list[float]:
        [vector] = self._raw([self.config.query_prefix + text], self.config.query_task_type)
        return l2_normalise(vector, self.config.dimension)


class HashingEmbedder(_Batched):
    """TEST DOUBLE (term hashing): no semantics, for wiring and smoke tests only."""

    def __init__(self, config: EmbeddingConfig) -> None:
        self.config = config
        self._inner = HashingTestEmbedder(dimension=config.dimension, revision=config.revision)

    def _raw(self, texts: list[str], task_type: str | None) -> list[list[float]]:
        return self._inner.embed(texts)


class LocalModelEmbedder(_Batched):
    """A pinned sentence-transformers model (BGE-M3, Qwen3-Embedding, ...) from the local cache."""

    def __init__(self, config: EmbeddingConfig) -> None:
        if (
            config.provider != "sentence_transformers"
            or not re.fullmatch(r"[0-9a-f]{40}", config.revision)
            or config.max_seq_length is None
            or config.document_task_type is not None
            or config.query_task_type is not None
        ):
            raise EmbeddingError(
                "local semantic embedding requires a pinned revision and token limit; "
                "use text prefixes for encoding"
            )
        self.config = config
        self._inner: SentenceTransformerEmbedder | None = None
        self._init_lock = threading.Lock()  # one model per process, also under concurrent calls

    def _raw(self, texts: list[str], task_type: str | None) -> list[list[float]]:
        if self._inner is None:
            with self._init_lock:
                if self._inner is None:
                    self._inner = SentenceTransformerEmbedder(
                        self.config.spec(),
                        local_files_only=True,
                        batch_size=self.config.batch_size,
                    )
        return self._inner.embed(texts)


def _urlopen(request: urllib.request.Request, timeout: float) -> bytes:
    # SEC9C-09: no redirect is followed (the key would go along) and the body is size-capped.
    return fetch(request, timeout, 32 * 1024 * 1024)


class GeminiEmbedder(_Batched):
    """Gemini API ``models/{model}:batchEmbedContents`` (one embedding per input text).

    ``remote``/``destination`` let the ELT job require a signed per-run approval with a text
    budget for exactly this destination before any text is sent (C5)."""

    remote = True
    destination = "generativelanguage.googleapis.com"

    def __init__(
        self,
        config: EmbeddingConfig,
        api_key: str,
        *,
        transport: Transport = _urlopen,
        timeout_s: float = 30.0,
    ) -> None:
        if not api_key:
            raise EmbeddingError("the Gemini embedding provider needs an API key")
        self.config = config
        self._key = api_key
        self._transport = transport
        self._timeout = timeout_s
        self._url = f"{GEMINI_BASE}/models/{config.model_id}:batchEmbedContents"

    def _raw(self, texts: list[str], task_type: str | None) -> list[list[float]]:
        requests: list[dict[str, Any]] = []
        for text in texts:
            item: dict[str, Any] = {
                "model": f"models/{self.config.model_id}",
                "content": {"parts": [{"text": text}]},
                "outputDimensionality": self.config.dimension,
            }
            if task_type:
                item["taskType"] = task_type
            requests.append(item)
        request = urllib.request.Request(
            self._url,
            data=json.dumps({"requests": requests}).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": self._key},
            method="POST",
        )
        try:
            raw = self._transport(request, self._timeout)
        except urllib.error.HTTPError as exc:
            raise EmbeddingError(f"Gemini embedding HTTP {exc.code}") from None
        except OSError as exc:  # URLError, TimeoutError and connection resets
            raise EmbeddingError(
                f"Gemini embedding transport failure: {type(exc).__name__}"
            ) from None
        try:
            data = json.loads(raw)
            return [list(e["values"]) for e in data["embeddings"]]
        except (ValueError, KeyError, TypeError):
            raise EmbeddingError("Gemini embedding returned an unexpected payload") from None


class RemoteEmbeddingNotApproved(EmbeddingError):
    """SEC9C-09: document and query text leave the system only after an explicit approval."""


def make_embedder(config: EmbeddingConfig, env: Mapping[str, str]) -> TextEmbedder:
    if config.provider == "hashing_test":
        return HashingEmbedder(config)
    if config.provider == "sentence_transformers":
        return LocalModelEmbedder(config)
    # A remote embedder sends every chunk (ELT) or question (retrieval) to the provider. It needs
    # its own explicit approval, separate from the presence of an API key.
    if env.get("SARAG_REMOTE_EMBEDDING_APPROVED") != "1":
        raise RemoteEmbeddingNotApproved("remote embedding is not approved")
    return GeminiEmbedder(config, env.get("GEMINI_API_KEY", ""))
