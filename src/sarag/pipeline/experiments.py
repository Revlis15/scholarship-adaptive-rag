"""Experiment metadata: what was run, on which corpus/index versions, against which gold set.

Only the record is defined here; running evaluations (E0/E1/E2, metrics) is later work.
Records are stored in ``rag.experiments`` (``sarag.storage.postgres``) and artifacts under
the ``experiments/<experiment_id>/`` prefix of the artifact bucket.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from sarag.pipeline.config import PipelineConfig


class ExperimentRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    experiment_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    pipeline: PipelineConfig
    index_id: str | None = None
    corpus_label: str | None = None
    golden_ref: str | None = None  # e.g. gold dataset release + sha256
    qrel_ref: str | None = None
    status: Literal["PLANNED", "RUNNING", "DONE", "FAILED"] = "PLANNED"
    metrics: dict[str, float] = Field(default_factory=dict)
    artifacts: list[str] = Field(default_factory=list)  # gs:// or file URIs
    notes: str | None = None

    def versions(self) -> dict[str, Any]:
        return {
            "pipeline_config_hash": self.pipeline.config_hash,
            "chunking_hash": self.pipeline.chunking.config_hash,
            "embedding_model_key": self.pipeline.embedding.model_key,
            "index_id": self.index_id,
        }
