"""SC29 versioned request envelope (HTTP/CLI)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from sarag.contracts.ids import UUID4, SHA256Hex


class RequestEnvelope(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["v1"] = "v1"
    trace_id: UUID4
    config_hash: SHA256Hex | None = None
    locale: Literal["vi-VN"] = "vi-VN"
