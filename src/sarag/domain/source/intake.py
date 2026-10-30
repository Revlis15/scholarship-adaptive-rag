"""Raw artifact intake: recompute the full SHA-256 and quarantine mismatches (SC02, ER04)."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import new_uuid4, sha256_hex
from sarag.domain.source.models import CaptureKind, RawArtifact
from sarag.domain.source.ports import ArtifactStorePort


class QuarantineRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    candidate_name: str
    expected_sha256: str
    actual_sha256: str
    byte_length: int
    reason: str


class ArtifactIntake:
    """Accepts candidate bytes only when their computed SHA equals the expected one.

    The filename never decides which bytes win; mismatching candidates are recorded
    in quarantine and nothing is written to the immutable store.
    """

    def __init__(self, store: ArtifactStorePort) -> None:
        self._store = store
        self._by_sha: dict[str, RawArtifact] = {}
        self.quarantine: list[QuarantineRecord] = []

    def accept(
        self,
        data: bytes,
        *,
        expected_sha256: str,
        mime: str,
        candidate_name: str,
        capture_method: CaptureKind,
    ) -> RawArtifact:
        actual = sha256_hex(data)
        if actual != expected_sha256:
            self.quarantine.append(
                QuarantineRecord(
                    candidate_name=candidate_name,
                    expected_sha256=expected_sha256,
                    actual_sha256=actual,
                    byte_length=len(data),
                    reason=ErrorCode.HASH_MISMATCH,
                )
            )
            raise ContractError(
                ErrorCode.HASH_MISMATCH,
                "candidate bytes do not match the expected SHA-256; quarantined",
                {"candidate_name": candidate_name, "expected": expected_sha256, "actual": actual},
            )
        existing = self._by_sha.get(actual)
        if existing is not None:
            return existing
        artifact = RawArtifact(
            artifact_id=new_uuid4(),
            sha256=actual,
            byte_length=len(data),
            mime=mime,
            immutable_ref=self._store.put(data),
            capture_method=capture_method,
            acquired_at=datetime.now(UTC),
        )
        self._by_sha[actual] = artifact
        return artifact
