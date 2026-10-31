"""Opt-in local embedding adapter (sentence-transformers), outside CI.

Not a project dependency: the pinned optional environment is
``env/local-model-requirements-{windows,linux}.txt`` (sentence-transformers 6.2.0, torch
2.15.0). It loads a model only from the local Hugging Face cache by default (no download),
at an immutable 40-hex commit revision; a moving ref such as ``main`` is rejected. The
loaded model's output dimension and input length must equal the pin, or loading fails.

Truncation policy: inputs longer than the pinned ``max_seq_length`` tokens (special tokens
included) are truncated by the model, as the model card prescribes; the adapter counts
them so a smoke run reports how many chunks were not embedded in full.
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
        batch_size: int = 1,
    ) -> None:
        if not _COMMIT.fullmatch(spec.revision):
            raise ValueError("revision must be an immutable 40-hex commit, not a branch or tag")
        if spec.max_seq_length is None:
            raise ValueError("a real model needs a pinned max_seq_length (truncation policy)")
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        module: Any = importlib.import_module("sentence_transformers")
        self._model: Any = module.SentenceTransformer(
            spec.model_id,
            revision=spec.revision,
            device=device,
            local_files_only=local_files_only,
        )
        dimension_of = getattr(self._model, "get_embedding_dimension", None) or (
            self._model.get_sentence_embedding_dimension  # sentence-transformers < 6
        )
        dimension = dimension_of()
        if dimension != spec.dimension:
            raise ValueError(f"model dimension {dimension} differs from the pin {spec.dimension}")
        self._model.max_seq_length = spec.max_seq_length
        if self._model.max_seq_length != spec.max_seq_length:
            raise ValueError("the model does not accept the pinned max_seq_length")
        self._spec = spec
        self._batch_size = batch_size
        self.embedded_inputs = 0
        self.truncated_inputs = 0

    @property
    def spec(self) -> VersionedModelSpec:
        return self._spec

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        texts = list(texts)
        limit = self._spec.max_seq_length
        lengths = [len(ids) for ids in self._model.tokenizer(texts, truncation=False)["input_ids"]]
        self.embedded_inputs += len(texts)
        self.truncated_inputs += sum(1 for n in lengths if limit is not None and n > limit)
        vectors = self._model.encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=False,  # the domain applies the pinned L2 normalization
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [[float(x) for x in row] for row in vectors]
