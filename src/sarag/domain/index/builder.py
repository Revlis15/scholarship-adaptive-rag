"""PC08 IndexBuilder (M2A): sandbox manifests, atomic staged builds, immutable membership.

Gate order for ``build``: request -> config -> manifest integrity -> mode / admission policy
-> registry scopes. A gate
failure creates no build record. After that the build is STAGING -> BUILDING and either
reaches VALIDATED with every stage checked, or ends FAILED with all staged data discarded;
membership becomes readable only at VALIDATED. Nothing here publishes a build (PC09).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any, NoReturn, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, NonNegativeInt, ValidationError

from sarag.contracts.errors import ContractError, ErrorCode, ImmutablePayloadConflict
from sarag.contracts.ids import NonEmptyStr, SHA256Hex, canonical_json, content_id, sha256_hex
from sarag.contracts.locators import canonical_locator_set, locator_within
from sarag.domain.admission.models import AdmissionPort, DenyAllAdmission
from sarag.domain.index.builds import (
    DENSE_STAGE,
    INDEX_NAMESPACES,
    LEXICAL_STAGE,
    REQUIRED_POSTBUILD_CHECKS,
    SANDBOX_POLICY,
    SANDBOX_ROLE,
    ApprovedSourceManifest,
    ApprovedVariantEntry,
    BuildConfig,
    BuildEvent,
    BuildRequest,
    BuildState,
    CheckKind,
    CheckRef,
    IndexBuild,
    IndexedChunkRef,
    ManifestPolicy,
    SandboxEntryRequest,
    StageSpec,
    VersionedModelSpec,
    build_identity,
    chunk_ids_sha256,
    membership_sha256,
)
from sarag.domain.index.chunking import StructureAwareChunker
from sarag.domain.index.models import BuildMode, Chunk, ChunkRequest, chunk_identity
from sarag.domain.knowledge.contacts import trusted_policy_pin
from sarag.domain.knowledge.ports import ExtractionRepository
from sarag.domain.source.models import SourceType
from sarag.domain.source.ports import SourceRegistryPort

# Codes a failed build reports as themselves; any other failure is INDEX_BUILD_FAILED (ER11).
_SPECIFIC_BUILD_CODES = frozenset({ErrorCode.CONFIG_MISMATCH, ErrorCode.VECTOR_VERSION_MISMATCH})


class StageReport(BaseModel):
    """What a stage claims it staged; the builder checks it before VALIDATED (A05)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: NonEmptyStr
    version: NonEmptyStr
    entry_count: NonNegativeInt
    chunk_ids_sha256: SHA256Hex
    tokenizer_id: NonEmptyStr | None = None
    model: VersionedModelSpec | None = None
    # M2B (PR #5 R05): digest of the staged index payload (postings / vectors), recorded
    # by the builder at VALIDATED and compared with the live payload on every read.
    payload_sha256: SHA256Hex | None = None


class IndexStage(Protocol):
    """One lexical/vector/snapshot index stage. Staged data is keyed by build and is never
    served by itself: the builder exposes a build only once it is VALIDATED."""

    @property
    def spec(self) -> StageSpec: ...

    def stage(self, build_id: str, chunks: Sequence[Chunk]) -> StageReport: ...

    def discard(self, build_id: str) -> None: ...


class ChunkSnapshotStage:
    """M2A stage: an immutable snapshot of the staged chunk payload digests per build.

    It is not a retriever and computes no score; BM25 and dense stages are M2B.
    """

    spec = StageSpec(name="chunk_snapshot", version="1")

    def __init__(self) -> None:
        self._staged: dict[str, dict[str, str]] = {}

    def stage(self, build_id: str, chunks: Sequence[Chunk]) -> StageReport:
        entries = {
            c.chunk_id: sha256_hex(canonical_json(c.model_dump(mode="json"))) for c in chunks
        }
        self._staged[build_id] = entries
        return StageReport(
            name=self.spec.name,
            version=self.spec.version,
            entry_count=len(entries),
            chunk_ids_sha256=chunk_ids_sha256(list(entries)),
        )

    def discard(self, build_id: str) -> None:
        self._staged.pop(build_id, None)

    def staged(self, build_id: str) -> dict[str, str]:
        return dict(self._staged.get(build_id, {}))


# A last self-check of the trusted policy. It proves nothing on its own: identity is checked first.
EMAIL_CANARY_DOMAIN = "canary.example.invalid"
EMAIL_CANARY = f"policy check first.last@{EMAIL_CANARY_DOMAIN} end"


def default_build_config(chunk_config_hash: str) -> BuildConfig:
    return BuildConfig(chunk_config_hash=chunk_config_hash, stages=[ChunkSnapshotStage.spec])


class ManifestAuthorityPort(Protocol):
    def is_signed(self, manifest_id: str, auth_ref: str) -> bool:
        """Server-side check that ``auth_ref`` is a signed release of this manifest (SC11)."""
        ...

    def signed_config_hash(self, auth_ref: str) -> str | None:
        """The build config the signers approved. A build under any other config is refused."""
        ...


class DenyAllManifestAuthority:
    """M2A default: no manifest signing workflow exists (PC04), so nothing is signed."""

    def is_signed(self, manifest_id: str, auth_ref: str) -> bool:
        return False

    def signed_config_hash(self, auth_ref: str) -> str | None:
        return None


class _BuildFailure(Exception):
    def __init__(self, cause: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(cause)
        self.cause = cause
        self.details = details or {}


class IndexBuilder:
    """PC08 ``IndexBuilder.build`` plus the M2A read side and the PC09 negative guard."""

    def __init__(
        self,
        chunker: StructureAwareChunker,
        runs: ExtractionRepository,
        registry: SourceRegistryPort,
        config: BuildConfig,
        stages: Iterable[IndexStage],
        *,
        admissions: AdmissionPort | None = None,
        manifest_authority: ManifestAuthorityPort | None = None,
        candidate_policies: Iterable[ManifestPolicy] = (),
    ) -> None:
        by_name = {s.spec.name: s for s in stages}
        if [s.name for s in config.stages if by_name.get(s.name) is None]:
            raise ValueError("build config names a stage that is not wired")
        if any(by_name[s.name].spec != s for s in config.stages):
            raise ValueError("wired stage version differs from the build config")
        self._chunker = chunker
        self._runs = runs
        self._registry = registry
        self._config = BuildConfig.model_validate(config.model_dump(mode="json"))  # own copy
        self._stages = [by_name[s.name] for s in config.stages]
        self._admissions = admissions or DenyAllAdmission()
        self._authority = manifest_authority or DenyAllManifestAuthority()
        self._candidate_policies = {
            p.policy_hash: p
            for p in candidate_policies
            if p.build_mode is BuildMode.CANDIDATE_BUILD
        }
        self._manifests: dict[str, ApprovedSourceManifest] = {}
        self._builds: dict[str, IndexBuild] = {}
        self._events: dict[str, list[BuildEvent]] = {}
        self._members: dict[str, dict[str, IndexedChunkRef]] = {}
        self._reports: dict[str, list[StageReport]] = {}
        self._checks: dict[str, CheckRef] = {}

    @property
    def config(self) -> BuildConfig:
        return self._config.model_copy(deep=True)

    @property
    def config_hash(self) -> str:
        return self._config.config_hash

    # --- SC11 manifests ---------------------------------------------------------------

    def create_sandbox_manifest(
        self,
        entries: Iterable[SandboxEntryRequest | dict[str, Any]],
        snapshot_name: str | None = None,
    ) -> ApprovedSourceManifest:
        """A02: a SANDBOX_DEV manifest from registered synthetic extractions only. Hashes,
        chunk set, role and scopes are derived server-side; callers give run + spans."""
        try:
            requests = [
                e if isinstance(e, SandboxEntryRequest) else SandboxEntryRequest.model_validate(e)
                for e in entries
            ]
        except ValidationError as exc:
            raise ContractError(
                ErrorCode.INPUT_INVALID,
                "malformed sandbox manifest entry",
                {"errors": exc.error_count()},
            ) from None
        built: list[ApprovedVariantEntry] = []
        for req in requests:
            run = self._runs.get(req.parser_run_id)
            chunkset = self._chunker.chunk(
                ChunkRequest(
                    parser_run_id=run.parser_run_id,
                    config_hash=self._config.chunk_config_hash,
                    build_mode=BuildMode.SANDBOX_DEV,
                    allowlisted_spans=req.allowlisted_spans,
                )
            )
            assert run.clean_sha256 is not None  # the chunker only accepts EXTRACTED runs
            built.append(
                ApprovedVariantEntry(
                    source_variant_id=run.source_variant_id,
                    raw_sha256=run.raw_sha256,
                    clean_sha256=run.clean_sha256,
                    parser_run_id=run.parser_run_id,
                    chunkset_id=chunkset.chunkset_id,
                    role=SANDBOX_ROLE,
                    allowlisted_spans=req.allowlisted_spans,
                    scope_ids=[
                        s.scope_id for s in self._registry.scopes_for(run.source_variant_id)
                    ],
                )
            )
        if not built or len({e.source_variant_id for e in built}) != len(built):
            raise ContractError(
                ErrorCode.INPUT_INVALID, "a sandbox manifest needs one entry per variant"
            )
        return self.put_manifest(
            ApprovedSourceManifest.create(SANDBOX_POLICY, built, snapshot_name)
        )

    def put_manifest(self, manifest: ApprovedSourceManifest) -> ApprovedSourceManifest:
        """Stores an immutable manifest. Storing is not authorization: ``build`` re-checks it.

        The stored record is a fresh object validated from the caller's JSON, so the caller
        keeps no reference into the store and an object built without validation (or edited
        after it) is rejected when its content does not hash to its ``manifest_id``.
        """
        try:
            fresh = ApprovedSourceManifest.model_validate(manifest.model_dump(mode="json"))
        except ValidationError as exc:
            raise ContractError(
                ErrorCode.INPUT_INVALID,
                "manifest content does not match its manifest_id",
                {"errors": exc.error_count()},
            ) from None
        existing = self._manifests.setdefault(fresh.manifest_id, fresh)
        if existing != fresh:
            raise ImmutablePayloadConflict("approved_source_manifest", fresh.manifest_id)
        return existing.model_copy(deep=True)

    def get_manifest(self, manifest_id: str) -> ApprovedSourceManifest:
        """The stored manifest, after re-checking that its content still hashes to its ID."""
        manifest = self._manifests.get(manifest_id)
        if manifest is None:
            raise ContractError(
                ErrorCode.INPUT_INVALID, "unknown manifest_id", {"manifest_id": manifest_id}
            )
        try:
            ApprovedSourceManifest.model_validate(manifest.model_dump(mode="json"))
        except ValidationError:  # stored bytes changed under their ID: integrity fault (O2)
            raise ImmutablePayloadConflict("approved_source_manifest", manifest_id) from None
        return manifest.model_copy(deep=True)

    # --- PC08 ---------------------------------------------------------------------------

    def build(
        self, request: BuildRequest | dict[str, Any]
    ) -> tuple[IndexBuild, list[IndexedChunkRef]]:
        if not isinstance(request, BuildRequest):
            try:
                request = BuildRequest.model_validate(request)
            except ValidationError as exc:
                raise ContractError(
                    ErrorCode.INPUT_INVALID, "malformed BuildRequest", {"errors": exc.error_count()}
                ) from None
        if request.config_hash != self.config_hash or (
            self._config.chunk_config_hash != self._chunker.config_hash
        ):
            raise ContractError(
                ErrorCode.BUILD_CONFIG_INVALID,
                "config_hash does not match the index builder configuration",
                {"expected": self.config_hash, "got": request.config_hash},
            )
        manifest = self.get_manifest(request.manifest_id)
        self._authorize(request, manifest)

        build_id = build_identity(manifest.manifest_id, self.config_hash, request.mode)
        if build_id in self._builds:  # PC08 idempotency: same manifest + config + mode
            current = self.get(build_id)
            if current.status is BuildState.VALIDATED:
                return current, self.members(build_id)
            raise ContractError(
                ErrorCode.INDEX_BUILD_FAILED,
                "this build did not validate; a new attempt needs a changed manifest or config",
                {"build_id": build_id, "status": current.status.value},
            )

        self._builds[build_id] = IndexBuild(
            build_id=build_id,
            mode=request.mode,
            manifest_hash=manifest.manifest_id,
            config_hash=self.config_hash,
            status=BuildState.STAGING,
            model_versions=self._config.model_versions,
            tokenizer_id=self._config.tokenizer_id,
        )
        self._events[build_id] = [
            BuildEvent(build_id=build_id, seq=0, from_state=None, to_state=BuildState.STAGING)
        ]
        try:
            self._advance(build_id, BuildState.BUILDING)
            refs, chunks = self._derive_members(build_id, manifest, request.mode)
            if request.mode is not BuildMode.SANDBOX_DEV:
                # The wired model and stages are fixed for a build; re-read them at the last point
                # before any text can leave (IR-09).
                self._authorize_config(str(request.auth_ref))
            reports = self._stage(build_id, chunks)
            self._validate(refs, reports)
        except Exception as exc:
            for stage in self._stages:
                stage.discard(build_id)
            if isinstance(exc, ContractError) and exc.code in _SPECIFIC_BUILD_CODES:
                self._advance(build_id, BuildState.FAILED, exc.code, exc.code.value)
                raise
            if isinstance(exc, _BuildFailure):
                cause, details = exc.cause, exc.details
            elif isinstance(exc, ContractError):
                cause, details = exc.code.value, exc.details or {}
            else:  # integrity faults (O2) stay private and surface as redacted ER25
                self._advance(build_id, BuildState.FAILED, ErrorCode.INTERNAL_ERROR, "INTERNAL")
                raise
            self._advance(build_id, BuildState.FAILED, ErrorCode.INDEX_BUILD_FAILED, cause)
            raise ContractError(
                ErrorCode.INDEX_BUILD_FAILED,
                "index build failed; no partial index is readable",
                {"build_id": build_id, "cause": cause, **details},
            ) from None
        # Atomic commit: membership and reports become visible together with VALIDATED.
        self._members[build_id] = refs
        # Owned snapshots (PR #5 R09): the payload digests are the read-time trust anchor, so
        # the builder keeps validated copies, never the objects a stage handed back.
        self._reports[build_id] = [StageReport.model_validate(r.model_dump()) for r in reports]
        self._advance(build_id, BuildState.VALIDATED)
        return self.get(build_id), self.members(build_id)

    def _authorize(self, request: BuildRequest, manifest: ApprovedSourceManifest) -> None:
        self._authorize_mode(request, manifest)
        self._authorize_scopes(manifest)

    def _authorize_scopes(self, manifest: ApprovedSourceManifest) -> None:
        # Scopes are server-authoritative: a manifest, even one whose hash was recomputed
        # correctly, cannot add, drop or invent scopes for a variant (PR #3 review).
        for entry in manifest.sources:
            if entry.scope_ids != self._registry_scopes(entry.source_variant_id):
                raise ContractError(
                    ErrorCode.SCOPE_DISALLOWED,
                    "manifest scopes differ from the registry scopes of the variant",
                    {"source_variant_id": str(entry.source_variant_id)},
                )

    def _registry_scopes(self, variant_id: UUID) -> tuple[UUID, ...]:
        """The variant's registry scope IDs in the canonical (E5) manifest order."""
        scopes = {str(s.scope_id) for s in self._registry.scopes_for(variant_id)}
        return tuple(UUID(s) for s in sorted(scopes))

    def _authorize_mode(self, request: BuildRequest, manifest: ApprovedSourceManifest) -> None:
        if request.mode is BuildMode.SANDBOX_DEV:
            if request.auth_ref is not None:
                raise ContractError(ErrorCode.INPUT_INVALID, "SANDBOX_DEV takes no auth_ref")
            if manifest.policy_hash != SANDBOX_POLICY.policy_hash:
                raise ContractError(
                    ErrorCode.BUILD_MODE_DENIED, "manifest is not a sandbox manifest"
                )
            for entry in manifest.sources:
                variant = self._registry.find_variant(entry.source_variant_id)
                source = self._registry.get_source(variant.source_id) if variant else None
                if (
                    source is None
                    or source.source_type is not SourceType.SYNTHETIC_FIXTURE
                    or entry.role != SANDBOX_ROLE
                    or entry.admission_ref is not None
                ):
                    raise ContractError(
                        ErrorCode.BUILD_MODE_DENIED,
                        "SANDBOX_DEV is limited to registered synthetic fixture variants",
                        {"source_variant_id": str(entry.source_variant_id)},
                    )
            return
        # CANDIDATE_BUILD (V32-11 second stage): signed manifest, then a signed admission per
        # entry that matches its variant, policy, spans, scopes and role exactly.
        if request.auth_ref is None or not self._authority.is_signed(
            manifest.manifest_id, request.auth_ref
        ):
            raise ContractError(ErrorCode.ADMISSION_UNSIGNED, "no signed manifest release")
        self._authorize_config(request.auth_ref)
        policy = self._candidate_policies.get(manifest.policy_hash)
        if policy is None:
            raise ContractError(
                ErrorCode.POLICY_VERSION_MISMATCH, "manifest policy is not a candidate policy"
            )
        for entry in manifest.sources:
            decision = (
                self._admissions.resolve(str(entry.admission_ref))
                if entry.admission_ref is not None
                else None
            )
            if (
                decision is None
                or not decision.is_signed_approval
                or decision.source_variant_id != entry.source_variant_id
            ):
                raise ContractError(
                    ErrorCode.ADMISSION_UNSIGNED,
                    "no signed admission for a manifest entry",
                    {"source_variant_id": str(entry.source_variant_id)},
                )
            if decision.policy_version != policy.policy_version:
                raise ContractError(
                    ErrorCode.POLICY_VERSION_MISMATCH,
                    "admission policy differs from the manifest policy",
                    {"source_variant_id": str(entry.source_variant_id)},
                )
            if (
                decision.role != entry.role
                or canonical_locator_set(decision.allowlisted_spans or [])
                != canonical_locator_set(list(entry.allowlisted_spans))
                or not set(entry.scope_ids) <= set(decision.approved_scopes or [])
            ):
                raise ContractError(
                    ErrorCode.ADMISSION_UNSIGNED,
                    "manifest entry is not covered by its signed admission",
                    {"source_variant_id": str(entry.source_variant_id)},
                )

    def _effective_config(self) -> BuildConfig:
        """The config rebuilt from the wired chunker and stages, not from what a caller declared.
        A stage that indexes text and cannot state its pins cannot be verified: refused."""
        pins: dict[str, Any] = {}
        for stage in self._stages:
            read = getattr(stage, "effective_pins", None)
            if read is None:
                if stage.spec.name in (LEXICAL_STAGE, DENSE_STAGE):
                    raise ContractError(
                        ErrorCode.BUILD_CONFIG_INVALID,
                        "an index stage does not report its effective configuration",
                        {"stage": stage.spec.name},
                    )
                continue
            stated = read()
            policy = stated.get("index_input_policy")
            if "index_input_policy" in pins and pins["index_input_policy"] != policy:
                raise ContractError(
                    ErrorCode.BUILD_CONFIG_INVALID, "index stages run different input policies"
                )
            pins.update(stated)
        return BuildConfig(
            chunk_config_hash=self._chunker.config_hash,
            stages=tuple(s.spec for s in self._stages),
            **pins,
        )

    def _authorize_config(self, auth_ref: str) -> None:
        """N1: the signature binds the configuration that will really run. Checked before any
        chunk is read, so nothing reaches a provider under an unsigned configuration."""
        signed = self._authority.signed_config_hash(auth_ref)
        effective = self._effective_config()
        if signed is None or effective.config_hash != signed or self.config_hash != signed:
            raise ContractError(
                ErrorCode.BUILD_CONFIG_INVALID,
                "the running build configuration is not the one the release signed",
                {"signed": signed, "effective": effective.config_hash},
            )
        for stage in self._stages:
            if stage.spec.name not in (LEXICAL_STAGE, DENSE_STAGE):
                continue
            policy = getattr(stage, "input_policy", None)
            if (
                policy is None
                or trusted_policy_pin(policy) is None
                or EMAIL_CANARY_DOMAIN in policy.apply(EMAIL_CANARY)
            ):
                raise ContractError(
                    ErrorCode.BUILD_CONFIG_INVALID,
                    "a candidate index stage must run the trusted input policy",
                    {"stage": stage.spec.name},
                )

    def _derive_members(
        self, build_id: str, manifest: ApprovedSourceManifest, mode: BuildMode
    ) -> tuple[dict[str, IndexedChunkRef], list[Chunk]]:
        """A04: re-derive every entry's chunk set through PC07 (extraction state, QA, exclusions,
        admission/sandbox policy) and admit exactly the chunks it yields."""
        refs: dict[str, IndexedChunkRef] = {}
        chunks: list[Chunk] = []
        for entry in manifest.sources:
            where = {"source_variant_id": str(entry.source_variant_id)}
            run = self._runs.get(entry.parser_run_id)
            if (
                run.source_variant_id != entry.source_variant_id
                or run.raw_sha256 != entry.raw_sha256
                or run.clean_sha256 != entry.clean_sha256
            ):
                raise _BuildFailure("MANIFEST_LINEAGE_MISMATCH", where)
            sandbox = mode is BuildMode.SANDBOX_DEV
            chunkset = self._chunker.chunk(
                ChunkRequest(
                    parser_run_id=run.parser_run_id,
                    config_hash=self._config.chunk_config_hash,
                    build_mode=mode,
                    admission_ref=None if sandbox else str(entry.admission_ref),
                    allowlisted_spans=list(entry.allowlisted_spans) if sandbox else None,
                )
            )
            if chunkset.chunkset_id != entry.chunkset_id:
                raise _BuildFailure("STALE_CHUNKSET", where)
            document = self._runs.document(run.parser_run_id)
            blocks = {b.block_id: b for b in document.blocks} if document else {}
            for chunk_id in chunkset.chunk_ids:
                chunk = self._chunker.get_chunk(chunk_id)
                if (
                    chunk_identity(chunk) != chunk_id
                    or chunk.chunkset_id != entry.chunkset_id
                    or chunk.source_variant_id != entry.source_variant_id
                ):
                    raise _BuildFailure("CHUNK_IDENTITY_MISMATCH", {**where, "chunk_id": chunk_id})
                if not chunk.block_ids or not all(
                    b in blocks
                    and any(locator_within(blocks[b].locator, s) for s in entry.allowlisted_spans)
                    for b in chunk.block_ids
                ):
                    raise _BuildFailure("SPAN_NOT_ALLOWLISTED", {**where, "chunk_id": chunk_id})
                if chunk_id in refs:
                    raise _BuildFailure("DUPLICATE_MEMBERSHIP", {**where, "chunk_id": chunk_id})
                refs[chunk_id] = IndexedChunkRef(
                    build_id=build_id,
                    chunk_id=chunk_id,
                    source_variant_id=entry.source_variant_id,
                    index_namespace=INDEX_NAMESPACES[mode],
                    scope_role=entry.role,
                    admission_ref=entry.admission_ref,
                    allowed_scope_ids=entry.scope_ids,
                    span_refs=tuple(chunk.locator_refs),
                )
                chunks.append(chunk)
        if not refs:
            raise _BuildFailure("EMPTY_BUILD")
        return refs, chunks

    def _stage(self, build_id: str, chunks: list[Chunk]) -> list[StageReport]:
        reports = []
        for stage in self._stages:
            # Each stage gets its own deep copies: a stage cannot alter stored chunks.
            copies = [c.model_copy(deep=True) for c in chunks]
            try:
                reports.append(stage.stage(build_id, copies))
            except ContractError:
                raise
            except Exception as exc:
                raise _BuildFailure(
                    "STAGE_ERROR", {"stage": stage.spec.name, "error": type(exc).__name__}
                ) from None
        return reports

    def _validate(self, refs: dict[str, IndexedChunkRef], reports: list[StageReport]) -> None:
        """A05/A06: every stage indexed exactly the admitted chunks with the pinned config."""
        expected = chunk_ids_sha256(list(refs))
        for spec, report in zip(self._config.stages, reports, strict=True):
            # A real lexical / dense stage must prove its pin; omitting it is a mismatch.
            needs_tokenizer = spec.name == LEXICAL_STAGE
            needs_model = spec.name == DENSE_STAGE
            if (report.name, report.version) != (spec.name, spec.version) or (
                (needs_tokenizer or report.tokenizer_id is not None)
                and report.tokenizer_id != self._config.tokenizer_id
            ):
                raise ContractError(
                    ErrorCode.CONFIG_MISMATCH,
                    "stage output does not match the pinned build config",
                    {"stage": spec.name},
                )
            if (needs_model or report.model is not None) and (
                report.model != self._config.model_versions
            ):
                raise ContractError(
                    ErrorCode.VECTOR_VERSION_MISMATCH,
                    "stage model/dimension differs from the pinned build config",
                    {"stage": spec.name},
                )
            if (needs_tokenizer or needs_model) and report.payload_sha256 is None:
                raise _BuildFailure("UNATTESTED_STAGE", {"stage": spec.name})
            if report.entry_count != len(refs) or report.chunk_ids_sha256 != expected:
                raise _BuildFailure(
                    "INCOMPLETE_STAGE",
                    {"stage": spec.name, "entries": report.entry_count, "expected": len(refs)},
                )

    def _advance(
        self,
        build_id: str,
        state: BuildState,
        reason_code: ErrorCode | None = None,
        cause: str | None = None,
    ) -> None:
        events = self._events[build_id]
        events.append(events[-1].next(state, reason_code, cause))

    # --- read side ----------------------------------------------------------------------

    def get(self, build_id: str) -> IndexBuild:
        spec = self._builds.get(build_id)
        if spec is None:
            raise ContractError(
                ErrorCode.BUILD_NOT_AVAILABLE, "unknown build", {"build_id": build_id}
            )
        checks = [c for c in self._checks.values() if c.build_id == build_id]
        return spec.model_copy(
            update={
                "status": self._events[build_id][-1].to_state,
                "postbuild_checks": tuple(sorted(checks, key=lambda c: c.kind.value)) or None,
            }
        )

    def events(self, build_id: str) -> list[BuildEvent]:
        self.get(build_id)
        return list(self._events[build_id])

    def builds(self) -> list[IndexBuild]:
        return [self.get(b) for b in sorted(self._builds)]

    def require_validated(self, build_id: str, config_hash: str) -> IndexBuild:
        """The check a reader (M2B retrievers) runs before using a build (T09)."""
        build = self.get(build_id)
        if build.config_hash != config_hash:
            raise ContractError(
                ErrorCode.CONFIG_MISMATCH,
                "build config differs from the reader's config",
                {"build_id": build_id},
            )
        if build.status is not BuildState.VALIDATED:
            raise ContractError(
                ErrorCode.BUILD_NOT_VALIDATED,
                "build is not VALIDATED",
                {"build_id": build_id, "status": build.status.value},
            )
        return build

    def require_current(
        self, build_id: str, config_hash: str
    ) -> tuple[IndexBuild, list[IndexedChunkRef]]:
        """The M2B read gate: VALIDATED and pinned config (``require_validated``) are not
        proof that the membership is still valid, and neither is an earlier PASSED check
        (PR #3 R09/R10). Every read re-derives the membership now, through the manifest
        integrity check, the registry scopes and PC07 (extraction state, effective QA,
        exclusions, sandbox/admission policy), and requires the stored membership to equal
        it field by field; otherwise INDEX_STALE (ER13) and nothing is served."""
        build = self.require_validated(build_id, config_hash)
        manifest = self.get_manifest(build.manifest_hash)  # integrity fault -> redacted ER25
        try:
            self._authorize_scopes(manifest)
            derived, _ = self._derive_members(build_id, manifest, build.mode)
        except (ContractError, _BuildFailure) as exc:
            why = exc.code.value if isinstance(exc, ContractError) else exc.cause
            raise ContractError(
                ErrorCode.INDEX_STALE,
                "the build membership is no longer current",
                {"build_id": build_id, "cause": why},
            ) from None
        members = {k: r.model_copy(deep=True) for k, r in self._members[build_id].items()}
        if members.keys() != derived.keys():
            cause: str | None = "MEMBERSHIP_CHANGED"
        else:
            cause = self._leakage(build, manifest, members, derived)
        if cause is not None:
            raise ContractError(
                ErrorCode.INDEX_STALE,
                "the build membership is no longer current",
                {"build_id": build_id, "cause": cause},
            )
        return build, self.members(build_id)

    def members(self, build_id: str) -> list[IndexedChunkRef]:
        build = self.get(build_id)
        if build.status is not BuildState.VALIDATED:  # no partial serving
            raise ContractError(
                ErrorCode.BUILD_NOT_VALIDATED, "build is not VALIDATED", {"build_id": build_id}
            )
        # Records are deeply immutable; copies also keep callers out of the store's objects.
        stored = sorted(self._members[build_id].values(), key=lambda r: r.chunk_id)
        return [r.model_copy(deep=True) for r in stored]

    def member(self, build_id: str, chunk_id: str) -> IndexedChunkRef | None:
        """SC10 lookup by its composite key; None when the chunk is not in that build."""
        self.members(build_id)
        ref = self._members[build_id].get(chunk_id)
        return ref.model_copy(deep=True) if ref is not None else None

    def stage_reports(self, build_id: str) -> list[StageReport]:
        self.members(build_id)
        return [r.model_copy(deep=True) for r in self._reports[build_id]]

    # --- postbuild checks and the PC09 negative guard ------------------------------------

    def run_postbuild_checks(self, build_id: str) -> list[CheckRef]:
        """ER12 inputs, recorded server-side: rebuilding the membership from the manifest
        reproduces it exactly, and every stored member equals its server-derived record."""
        self.members(build_id)  # VALIDATED only
        build = self.get(build_id)
        members = {k: r.model_copy(deep=True) for k, r in self._members[build_id].items()}
        stored = membership_sha256(list(members.values()))
        results: list[tuple[CheckKind, bool, str | None, str | None]] = []
        try:
            manifest = self.get_manifest(build.manifest_hash)
        except ImmutablePayloadConflict:  # both checks fail; nothing is derived from it
            for kind in (CheckKind.REBUILD_IDENTICAL, CheckKind.MEMBERSHIP_LEAKAGE):
                results.append((kind, False, None, "MANIFEST_INTEGRITY"))
        else:
            rebuilt: str | None
            derived: dict[str, IndexedChunkRef] | None = None
            try:
                self._authorize_scopes(manifest)
                derived, _ = self._derive_members(build_id, manifest, build.mode)
                rebuilt = membership_sha256(list(derived.values()))
                failure = None if rebuilt == stored else "MEMBERSHIP_CHANGED"
            except (ContractError, _BuildFailure) as exc:
                rebuilt = None
                failure = exc.code.value if isinstance(exc, ContractError) else exc.cause
            results.append((CheckKind.REBUILD_IDENTICAL, failure is None, rebuilt, failure))
            leak = self._leakage(build, manifest, members, derived)
            results.append((CheckKind.MEMBERSHIP_LEAKAGE, leak is None, stored, leak))

        refs_out = []
        for kind, passed, observed, why in results:
            payload = {
                "build_id": build_id,
                "kind": kind.value,
                "passed": passed,
                "observed_sha256": observed,
                "failure": why,
            }
            check = CheckRef(check_id=content_id("postbuild_check", payload), **payload)
            self._checks.setdefault(check.check_id, check)
            refs_out.append(check)
        return refs_out

    def _leakage(
        self,
        build: IndexBuild,
        manifest: ApprovedSourceManifest,
        members: dict[str, IndexedChunkRef],
        derived: dict[str, IndexedChunkRef] | None,
    ) -> str | None:
        """Every stored member must be exactly the record the server derives now (all SC10
        fields), consistent with its manifest entry, and carry the registry scopes."""
        if derived is None:
            return "UNVERIFIABLE_MEMBERSHIP"  # nothing authoritative to compare against
        entries = {e.source_variant_id: e for e in manifest.sources}
        for key, ref in members.items():
            if key != ref.chunk_id or ref.build_id != build.build_id or derived.get(key) != ref:
                return "UNAUTHORIZED_MEMBER"
            if ref.allowed_scope_ids != self._registry_scopes(ref.source_variant_id):
                return "UNAUTHORIZED_SCOPE"
            entry = entries.get(ref.source_variant_id)
            try:
                chunk = self._chunker.get_chunk(ref.chunk_id)
            except KeyError:
                return "UNKNOWN_CHUNK"
            if (
                entry is None
                or chunk_identity(chunk) != ref.chunk_id
                or chunk.chunkset_id != entry.chunkset_id
                or ref.index_namespace != INDEX_NAMESPACES[build.mode]
                or ref.scope_role != entry.role
                or ref.admission_ref != entry.admission_ref
                or ref.allowed_scope_ids != entry.scope_ids
                or ref.span_refs != tuple(chunk.locator_refs)
            ):
                return "UNAUTHORIZED_MEMBER"
            variant = self._registry.find_variant(ref.source_variant_id)
            if build.mode is BuildMode.SANDBOX_DEV and (
                variant is None
                or self._registry.get_source(variant.source_id).source_type
                is not SourceType.SYNTHETIC_FIXTURE
            ):
                return "NON_SYNTHETIC_IN_SANDBOX"
        return None

    def validate_publish(
        self, build_id: str, postbuild_check_refs: Sequence[str], authorization_ref: str | None
    ) -> NoReturn:
        """PC09 guard only (M2A publishes nothing): every path fails closed, and no
        PublicationRef or PUBLISHED transition is ever written."""
        build = self.get(build_id)
        if build.status is not BuildState.VALIDATED:
            raise ContractError(
                ErrorCode.BUILD_NOT_VALIDATED, "only a VALIDATED build may be published"
            )
        passed = {
            check.kind
            for ref in postbuild_check_refs
            if (check := self._checks.get(ref)) is not None
            and check.build_id == build_id
            and check.passed
        }
        missing = sorted(k.value for k in REQUIRED_POSTBUILD_CHECKS - passed)
        if missing:
            raise ContractError(
                ErrorCode.POSTBUILD_CHECK_FAILED,
                "required postbuild checks are missing or failed",
                {"build_id": build_id, "missing": missing},
            )
        if build.mode is BuildMode.SANDBOX_DEV:
            raise ContractError(
                ErrorCode.BUILD_MODE_DENIED, "a SANDBOX_DEV build is never serve-eligible"
            )
        raise ContractError(ErrorCode.AUTH_DENIED, "no publication authority exists in M2A")
