"""PC08 BuildRequest, SC10 IndexedChunkRef, SC11 ApprovedSourceManifest, SC12 IndexBuild, ST02.

V3.1 names ``SourceRole``, ``ApprovedVariantEntry``, ``VersionedModelSpec``, ``CheckRef`` and
``BuildState`` without defining them; the shapes below are the M2A choices recorded in
``docs/CONTRACT_NOTES.md``.

Every collection field is a tuple of frozen models, so a record is immutable at every depth:
``frozen=True`` alone leaves nested lists mutable (PR #3 review). JSON dumps, and therefore
all content IDs, are the same as with lists.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal, Protocol, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from sarag.contracts.errors import ErrorCode, IllegalTransitionError
from sarag.contracts.ids import (
    UUID4,
    NonEmptyStr,
    SHA256Hex,
    canonical_json,
    content_id,
    sha256_hex,
)
from sarag.contracts.locators import TypedLocator, canonical_locator_set
from sarag.domain.index.models import BuildMode
from sarag.domain.knowledge.contacts import trusted_policy_pin
from sarag.domain.knowledge.models import canonical_variant_field

_FROZEN = ConfigDict(frozen=True, extra="forbid")

# SC10 scope_role of sandbox membership; the SourceRole vocabulary is not decided yet.
SANDBOX_ROLE = "SYNTHETIC_FIXTURE"
INDEX_NAMESPACES = {BuildMode.SANDBOX_DEV: "sandbox", BuildMode.CANDIDATE_BUILD: "candidate"}


class ManifestPolicy(BaseModel):
    """The server-side policy a manifest was assembled under; SC11 stores only its hash."""

    model_config = _FROZEN

    policy_id: NonEmptyStr
    policy_version: NonEmptyStr
    build_mode: BuildMode

    @property
    def policy_hash(self) -> str:
        return content_id("manifest_policy", self.model_dump(mode="json"))


SANDBOX_POLICY = ManifestPolicy(
    policy_id="SANDBOX_DEV_SYNTHETIC_ONLY", policy_version="1", build_mode=BuildMode.SANDBOX_DEV
)


class ApprovedVariantEntry(BaseModel):
    """SC11 entry: variant, exact raw/clean hashes, role, span allowlist, scope, approval."""

    model_config = _FROZEN

    source_variant_id: UUID4
    raw_sha256: SHA256Hex
    clean_sha256: SHA256Hex
    parser_run_id: SHA256Hex
    chunkset_id: SHA256Hex
    role: NonEmptyStr
    allowlisted_spans: tuple[TypedLocator, ...] = Field(min_length=1)
    scope_ids: tuple[UUID4, ...]
    admission_ref: UUID4 | None = None

    _variant_alias = model_validator(mode="before")(canonical_variant_field)

    def canonical(self) -> ApprovedVariantEntry:
        return self.model_validate(
            {
                **self.model_dump(mode="json"),
                "allowlisted_spans": canonical_locator_set(list(self.allowlisted_spans)),
                "scope_ids": sorted({str(s) for s in self.scope_ids}),
            }
        )


def manifest_identity(payload: dict[str, Any]) -> str:
    return content_id("approved_source_manifest", payload)


class ApprovedSourceManifest(BaseModel):
    """SC11. Content-addressed: ``manifest_id`` is the hash of every other field, so it is
    also the SC12 ``manifest_hash``. One entry per variant, in canonical order."""

    model_config = _FROZEN

    manifest_id: SHA256Hex
    policy_hash: SHA256Hex
    sources: tuple[ApprovedVariantEntry, ...] = Field(min_length=1)
    snapshot_name: str | None = None
    approved_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _canonical_and_content_addressed(self) -> Self:
        keys = [str(e.source_variant_id) for e in self.sources]
        if keys != sorted(set(keys)):
            raise ValueError("sources must be unique per variant and sorted by source_variant_id")
        if any(e != e.canonical() for e in self.sources):
            raise ValueError("entry spans and scope_ids must be canonical sets")
        if self.manifest_id != manifest_identity(self._payload()):
            raise ValueError("manifest_id does not match the manifest content")
        return self

    def _payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude={"manifest_id"})

    @classmethod
    def create(
        cls,
        policy: ManifestPolicy,
        entries: list[ApprovedVariantEntry],
        snapshot_name: str | None = None,
    ) -> ApprovedSourceManifest:
        sources = sorted((e.canonical() for e in entries), key=lambda e: str(e.source_variant_id))
        payload = {
            "policy_hash": policy.policy_hash,
            "sources": [e.model_dump(mode="json") for e in sources],
            "snapshot_name": snapshot_name,
            "approved_at": None,
        }
        return cls.model_validate({"manifest_id": manifest_identity(payload), **payload})


class SandboxEntryRequest(BaseModel):
    """A02 input for one sandbox manifest entry; everything else is derived server-side."""

    model_config = _FROZEN

    parser_run_id: SHA256Hex
    allowlisted_spans: list[TypedLocator] = Field(min_length=1)


class VersionedModelSpec(BaseModel):
    """An embedding model pin. M2B adds the vector normalization and the text prefixes the
    model expects, because each of them changes the vectors (defaults: none applied)."""

    model_config = _FROZEN

    model_id: NonEmptyStr
    revision: NonEmptyStr
    dimension: PositiveInt
    normalization: Literal["l2"] = "l2"
    query_prefix: str = ""
    passage_prefix: str = ""
    # Input token limit (truncation policy) of a real model; None for test doubles.
    max_seq_length: PositiveInt | None = None


class StageSpec(BaseModel):
    model_config = _FROZEN

    name: NonEmptyStr
    version: NonEmptyStr


# Stages whose reports must prove the pinned tokenizer / embedding model (PR #3 R08): for
# these a report that omits the pin fails the build instead of being trusted.
LEXICAL_STAGE = "bm25"
DENSE_STAGE = "dense"


class IndexInputPolicy(Protocol):
    """What an index stage does to chunk text before indexing it (CX-012)."""

    @property
    def policy_id(self) -> str: ...

    def apply(self, text: str) -> str: ...


def input_policy_pin(policy: IndexInputPolicy | None) -> str | None:
    """The value a build config records for a policy. It is derived from the object's identity, so
    a look-alike cannot state the pin of the trusted implementation."""
    if policy is None:
        return None
    return trusted_policy_pin(policy) or f"untrusted:{policy.policy_id}"


class BuildConfig(BaseModel):
    """Everything that shapes an index build (A06); its hash is the SC12 ``config_hash``."""

    model_config = _FROZEN

    chunk_config_hash: SHA256Hex
    stages: tuple[StageSpec, ...] = Field(min_length=1)
    tokenizer_id: NonEmptyStr | None = None
    model_versions: VersionedModelSpec | None = None
    # What every index stage does to chunk text first (CX-012). Unset is not serialized, so builds
    # without a policy keep their config hash.
    index_input_policy: NonEmptyStr | None = None

    @model_serializer(mode="wrap")
    def _without_unset_policy(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("index_input_policy") is None:
            data.pop("index_input_policy", None)
        return data

    @model_validator(mode="after")
    def _unique_stages(self) -> Self:
        names = [s.name for s in self.stages]
        if len(names) != len(set(names)):
            raise ValueError("stage names must be unique")
        if LEXICAL_STAGE in names and self.tokenizer_id is None:
            raise ValueError("a bm25 stage needs a pinned tokenizer_id")
        if DENSE_STAGE in names and self.model_versions is None:
            raise ValueError("a dense stage needs pinned model_versions")
        return self

    @property
    def config_hash(self) -> str:
        return content_id("index_build_config", self.model_dump(mode="json"))


class BuildRequest(BaseModel):
    """PC08 input. OFFICIAL_EVAL is not a build mode (SC12), so it fails validation."""

    model_config = _FROZEN

    mode: BuildMode
    manifest_id: SHA256Hex
    config_hash: SHA256Hex
    auth_ref: NonEmptyStr | None = None


def build_identity(manifest_hash: str, config_hash: str, mode: BuildMode) -> str:
    """SC12: digest of manifest + config + mode (PC08 idempotency fingerprint)."""
    return content_id(
        "index_build",
        {"manifest_hash": manifest_hash, "config_hash": config_hash, "mode": mode.value},
    )


class BuildState(StrEnum):
    """ST02."""

    STAGING = "STAGING"
    BUILDING = "BUILDING"
    VALIDATED = "VALIDATED"
    PUBLISHED = "PUBLISHED"
    RETIRED = "RETIRED"
    FAILED = "FAILED"


BUILD_TRANSITIONS: dict[BuildState, frozenset[BuildState]] = {
    BuildState.STAGING: frozenset({BuildState.BUILDING, BuildState.FAILED}),
    BuildState.BUILDING: frozenset({BuildState.VALIDATED, BuildState.FAILED}),
    # Only PC09 takes this edge, with passed postbuild checks; PC09 is not in M2A.
    BuildState.VALIDATED: frozenset({BuildState.PUBLISHED}),
    BuildState.PUBLISHED: frozenset({BuildState.RETIRED}),
    BuildState.RETIRED: frozenset(),
    BuildState.FAILED: frozenset(),  # a failed build is never restored in place
}


class CheckKind(StrEnum):
    REBUILD_IDENTICAL = "REBUILD_IDENTICAL"
    MEMBERSHIP_LEAKAGE = "MEMBERSHIP_LEAKAGE"


REQUIRED_POSTBUILD_CHECKS = frozenset(CheckKind)


class CheckRef(BaseModel):
    """A postbuild check result recorded server-side by the builder."""

    model_config = _FROZEN

    check_id: SHA256Hex
    build_id: SHA256Hex
    kind: CheckKind
    passed: bool
    observed_sha256: SHA256Hex | None = None
    failure: NonEmptyStr | None = None


class IndexBuild(BaseModel):
    """SC12: immutable build spec; ``status`` is read from the append-only event log."""

    model_config = _FROZEN

    build_id: SHA256Hex
    mode: BuildMode
    manifest_hash: SHA256Hex
    config_hash: SHA256Hex
    status: BuildState
    model_versions: VersionedModelSpec | None = None
    tokenizer_id: NonEmptyStr | None = None
    postbuild_checks: tuple[CheckRef, ...] | None = None
    created_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _deterministic_id(self) -> Self:
        if self.build_id != build_identity(self.manifest_hash, self.config_hash, self.mode):
            raise ValueError("build_id does not match manifest_hash + config_hash + mode")
        return self


class BuildEvent(BaseModel):
    model_config = _FROZEN

    build_id: SHA256Hex
    seq: NonNegativeInt
    from_state: BuildState | None
    to_state: BuildState
    reason_code: ErrorCode | None = None
    cause: str | None = None

    def next(
        self, to_state: BuildState, reason_code: ErrorCode | None = None, cause: str | None = None
    ) -> BuildEvent:
        if to_state not in BUILD_TRANSITIONS[self.to_state]:
            raise IllegalTransitionError("Build", self.to_state, to_state)
        return BuildEvent(
            build_id=self.build_id,
            seq=self.seq + 1,
            from_state=self.to_state,
            to_state=to_state,
            reason_code=reason_code,
            cause=cause,
        )


class IndexedChunkRef(BaseModel):
    """SC10. Composite key (build_id, chunk_id); one chunk may be a member of N builds."""

    model_config = _FROZEN

    build_id: SHA256Hex
    chunk_id: SHA256Hex
    source_variant_id: UUID4
    index_namespace: NonEmptyStr
    scope_role: NonEmptyStr
    index_entry_id: NonEmptyStr | None = None
    admission_ref: UUID4 | None = None
    allowed_scope_ids: tuple[UUID4, ...] | None = None
    span_refs: tuple[TypedLocator, ...] | None = None

    _variant_alias = model_validator(mode="before")(canonical_variant_field)

    @property
    def key(self) -> tuple[str, str]:
        return (self.build_id, self.chunk_id)


def membership_sha256(refs: list[IndexedChunkRef]) -> str:
    ordered = sorted(refs, key=lambda r: r.chunk_id)
    return content_id("index_membership", [r.model_dump(mode="json") for r in ordered])


def chunk_ids_sha256(chunk_ids: list[str]) -> str:
    """What every stage reports about the chunks it indexed: the sorted set of their IDs."""
    return sha256_hex(canonical_json(sorted(set(chunk_ids))))
