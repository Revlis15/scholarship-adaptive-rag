"""Opt-in local embedding adapter (sentence-transformers), outside CI.

Not a project dependency: run it with ``uv run --with sentence-transformers==<pinned>``.
It loads a model only from the local Hugging Face cache by default (no download), at an
immutable 40-hex commit revision; a moving ref such as ``main`` is rejected. The loaded
model's output dimension must equal the pin, or loading fails.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Sequence
from typing import Any

from sarag.domain.index.builds import VersionedModelSpec
from sarag.domain.retrieval.models import DenseBackend

_COMMIT = re.compile(r"^[0-9a-f]{40}$")


class SentenceTransformerEmbedder:
    backend: DenseBackend = "LOCAL_MODEL"

    def __init__(
        self,
        spec: VersionedModelSpec,
        *,
        local_files_only: bool = True,
        device: str = "cpu",
        batch_size: int = 16,
    ) -> None:
        if not _COMMIT.fullmatch(spec.revision):
            raise ValueError("revision must be an immutable 40-hex commit, not a branch or tag")
        module: Any = importlib.import_module("sentence_transformers")
        self._model: Any = module.SentenceTransformer(
            spec.model_id,
            revision=spec.revision,
            device=device,
            local_files_only=local_files_only,
        )
        dimension = self._model.get_sentence_embedding_dimension()
        if dimension != spec.dimension:
            raise ValueError(f"model dimension {dimension} differs from the pin {spec.dimension}")
        self._spec = spec
        self._batch_size = batch_size

    @property
    def spec(self) -> VersionedModelSpec:
        return self._spec

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = self._model.encode(
            list(texts),
            batch_size=self._batch_size,
            normalize_embeddings=False,  # the domain applies the pinned L2 normalization
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [[float(x) for x in row] for row in vectors]
