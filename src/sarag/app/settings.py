"""Runtime settings from environment variables (12-factor).

The RAG core never reads the environment; only this composition layer does, so the same
core runs locally, in GitHub Actions and later on Render (FastAPI) with Neon
(Postgres/pgvector + object storage) by swapping adapters, not core code.
"""

from __future__ import annotations

import os
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[3]


class Environment(StrEnum):
    LOCAL = "local"
    CI = "ci"
    STAGING = "staging"


class ArtifactBackend(StrEnum):
    LOCAL = "local"
    # Future: NEON_OBJECT = "neon_object" (S3-compatible), gated by ADR-002 AD2-06.


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    env: Environment = Environment.LOCAL
    fixtures_dir: Path = _REPO_ROOT / "fixtures" / "synthetic"
    artifact_backend: ArtifactBackend = ArtifactBackend.LOCAL
    artifact_store_dir: Path | None = None

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> Settings:
        env = os.environ if environ is None else environ
        values: dict[str, object] = {}
        if "SARAG_ENV" in env:
            values["env"] = env["SARAG_ENV"]
        if "SARAG_FIXTURES_DIR" in env:
            values["fixtures_dir"] = Path(env["SARAG_FIXTURES_DIR"])
        if "SARAG_ARTIFACT_BACKEND" in env:
            values["artifact_backend"] = env["SARAG_ARTIFACT_BACKEND"]
        if "SARAG_ARTIFACT_STORE_DIR" in env:
            values["artifact_store_dir"] = Path(env["SARAG_ARTIFACT_STORE_DIR"])
        return cls.model_validate(values)
