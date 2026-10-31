"""M2B baseline hybrid retriever (PC11-PC14): BM25 + dense + fixed RRF over one build.

Gate order for ``search`` (each failure returns nothing):

1. request shape and searchable terms ............................. INPUT_INVALID
2. server-side principal ceiling; filters may only narrow it ...... AUTH_DENIED / SCOPE_DISALLOWED
3. build VALIDATED, pinned build config, membership current now ... BUILD_NOT_AVAILABLE /
   BUILD_NOT_VALIDATED / CONFIG_MISMATCH / INDEX_STALE
4. namespace, tokenizer and model pins of build, indexes, embedder  BUILD_MODE_DENIED /
                                                                    CONFIG_MISMATCH /
                                                                    VECTOR_VERSION_MISMATCH
5. both indexes hold exactly the validated membership ............. INDEX_STALE

Then one immutable ``RetrievalPlan`` drives both legs, each prefiltered to the authorized
members; every candidate is re-checked against that membership before fusion, and every
returned chunk is re-resolved to its stored record. A failing leg fails the request
(RETRIEVER_UNAVAILABLE, never a knowledge gap); there is no single-leg fallback, rerank,
adaptive pass, or trust/conflict/gap signal in this baseline.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, PositiveInt, StringConstraints, ValidationError

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import NonEmptyStr, SHA256Hex, new_uuid4
from sarag.domain.index.builder import IndexBuilder
from sarag.domain.index.builds import INDEX_NAMESPACES, IndexedChunkRef
from sarag.domain.index.chunking import StructureAwareChunker
from sarag.domain.index.models import chunk_identity
from sarag.domain.retrieval.access import DenyAllRetrievalAccess, RetrievalAccessPort
from sarag.domain.retrieval.dense import DenseStage
from sarag.domain.retrieval.fusion import rrf_fuse
from sarag.domain.retrieval.lexical import Bm25Stage
from sarag.domain.retrieval.models import (
    BASELINE_PROFILE,
    RankedCandidate,
    RetrievalConfig,
    RetrievalDiagnostics,
    RetrievalHit,
    RetrievalPlan,
    RetrievalResult,
    ScopeFilter,
    ScoreKind,
)
from sarag.domain.retrieval.tokenizer import VietnameseTokenizer

MAX_QUERY_CHARS = 2000


class RetrievalRequest(BaseModel):
    """Caller input. The scope ceiling is resolved server-side from ``principal_id``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query: Annotated[str, StringConstraints(min_length=1, max_length=MAX_QUERY_CHARS)]
    principal_id: NonEmptyStr
    build_id: SHA256Hex
    filters: ScopeFilter | None = None
    top_k: PositiveInt | None = None


class BaselineHybridRetriever:
    def __init__(
        self,
        builder: IndexBuilder,
        chunker: StructureAwareChunker,
        tokenizer: VietnameseTokenizer,
        lexical: Bm25Stage,
        dense: DenseStage,
        config: RetrievalConfig,
        *,
        access: RetrievalAccessPort | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        build_config = builder.config
        if config.profile_id != BASELINE_PROFILE:
            raise ValueError("only the fixed baseline profile is served here")
        if (
            config.build_config_hash != builder.config_hash
            or config.tokenizer_id != build_config.tokenizer_id
            or config.tokenizer_id != tokenizer.tokenizer_id
            or lexical.tokenizer_id != tokenizer.tokenizer_id
            or config.model != build_config.model_versions
            or config.model != dense.embedder.spec
        ):
            raise ValueError("retrieval config, build config, analyzer and embedder disagree")
        self._builder = builder
        self._chunker = chunker
        self._tokenizer = tokenizer
        self._lexical = lexical
        self._dense = dense
        self._config = config
        self._access = access or DenyAllRetrievalAccess()
        self._clock = clock

    @property
    def config(self) -> RetrievalConfig:
        return self._config

    def search(self, request: RetrievalRequest | dict[str, Any]) -> RetrievalResult:
        started = self._clock()
        request = self._request(request)
        terms = self._tokenizer.terms(request.query)
        if not terms:
            raise ContractError(ErrorCode.INPUT_INVALID, "the query has no searchable terms")
        top_k = request.top_k or self._config.top_k
        if top_k > self._config.top_k:
            raise ContractError(
                ErrorCode.INPUT_INVALID,
                "top_k exceeds the pinned evidence budget",
                {"max": self._config.top_k},
            )
        ceiling = self._access.ceiling(request.principal_id)
        if ceiling is None:
            raise ContractError(ErrorCode.AUTH_DENIED, "the principal may not read any index")
        if request.filters is not None and not request.filters.narrows(ceiling):
            raise ContractError(
                ErrorCode.SCOPE_DISALLOWED, "filters may only narrow the authorized scope"
            )

        members = self._current_members(request.build_id)
        plan = RetrievalPlan(
            plan_id=new_uuid4(),
            query_id=new_uuid4(),
            build_id=request.build_id,
            config_hash=self._config.config_hash,
            scope_ceiling=ceiling,
            pass_no=1,
            bm25_k=self._config.bm25_k,
            dense_k=self._config.dense_k,
            filters=request.filters,
            retry_remaining=0,
            deadline_ms=self._config.deadline_ms,
        )
        scope = plan.effective_scope
        authorized = {cid: ref for cid, ref in members.items() if scope.admits(ref)}
        elapsed: dict[str, float] = {}

        mark = self._clock()
        lexical = self._leg(
            "bm25",
            lambda: self._lexical.search(plan, terms, authorized, self._config.bm25),
        )
        elapsed["bm25"] = self._deadline(plan, started, mark, "bm25")
        mark = self._clock()
        dense = self._leg(
            "dense",
            lambda: self._dense.search(
                plan,
                self._dense.embed_query(request.query, self._config.model),
                self._config.model,
                authorized,
            ),
        )
        elapsed["dense"] = self._deadline(plan, started, mark, "dense")
        # Fusion and the result only ever see candidates rebuilt from trusted records.
        lexical = [self._recheck(c, plan, members, authorized) for c in lexical]
        dense = [self._recheck(c, plan, members, authorized) for c in dense]

        fused = rrf_fuse(plan, self._config.config_hash, self._config.rrf, lexical, dense, top_k)
        by_leg = {(c.score_kind, c.chunk_id): c for c in fused.stage_scores}
        hits = tuple(
            self._hit(item, authorized[item.chunk_id], by_leg) for item in fused.items[:top_k]
        )
        elapsed["total"] = (self._clock() - started) * 1000
        diagnostics = RetrievalDiagnostics(
            profile_id=self._config.profile_id,
            retrieval_config_hash=self._config.config_hash,
            build_config_hash=self._config.build_config_hash,
            tokenizer_id=self._config.tokenizer_id,
            model=self._config.model,
            dense_backend=self._dense.embedder.backend,
            rrf_k=self._config.rrf.k,
            members=len(members),
            authorized_members=len(authorized),
            lexical_candidates=len(lexical),
            dense_candidates=len(dense),
            overlap=len({c.chunk_id for c in lexical} & {c.chunk_id for c in dense}),
            fused_candidates=len(fused.items),
            returned=len(hits),
            elapsed_ms=elapsed,
        )
        return RetrievalResult(plan=plan, hits=hits, diagnostics=diagnostics)

    # --- gates ----------------------------------------------------------------------------

    @staticmethod
    def _request(request: RetrievalRequest | dict[str, Any]) -> RetrievalRequest:
        if isinstance(request, RetrievalRequest):
            return request
        try:
            return RetrievalRequest.model_validate(request)
        except ValidationError as exc:
            raise ContractError(
                ErrorCode.INPUT_INVALID, "malformed RetrievalRequest", {"errors": exc.error_count()}
            ) from None

    def _current_members(self, build_id: str) -> dict[str, IndexedChunkRef]:
        try:
            build, refs = self._builder.require_current(build_id, self._config.build_config_hash)
        except ContractError as exc:
            if exc.code is not ErrorCode.BUILD_NOT_VALIDATED:
                raise
            # PC11 reports a build that cannot be served as ER10, not the PC08/PC09 ER11 code.
            raise ContractError(
                ErrorCode.BUILD_NOT_AVAILABLE, "the build is not servable", exc.details
            ) from None
        namespace = self._config.index_namespace
        if INDEX_NAMESPACES[build.mode] != namespace:
            raise ContractError(
                ErrorCode.BUILD_MODE_DENIED,
                "the build is outside this retriever's index namespace",
                {"build_id": build_id},
            )
        if build.tokenizer_id != self._config.tokenizer_id:
            raise ContractError(ErrorCode.CONFIG_MISMATCH, "build tokenizer differs from the pin")
        if build.model_versions != self._config.model:
            raise ContractError(
                ErrorCode.VECTOR_VERSION_MISMATCH, "build embedding model differs from the pin"
            )
        members = {r.chunk_id: r for r in refs}
        if any(r.index_namespace != namespace or r.build_id != build_id for r in refs):
            raise ContractError(ErrorCode.INDEX_STALE, "membership outside the build namespace")
        expected = frozenset(members)
        for leg, held in (
            ("bm25", self._lexical.chunk_ids(build_id)),
            ("dense", self._dense.chunk_ids(build_id)),
        ):
            if held != expected:  # missing index, extra entries or missing entries
                raise ContractError(
                    ErrorCode.INDEX_STALE,
                    "index entries differ from the validated membership",
                    {"build_id": build_id, "leg": leg},
                )
        if self._dense.model(build_id) != self._config.model:
            raise ContractError(
                ErrorCode.VECTOR_VERSION_MISMATCH, "vector index model differs from the pin"
            )
        # Same chunk IDs are not the same index (PR #5 R05): the live postings and vectors
        # must hash to the digests the builder recorded when the build became VALIDATED.
        committed = {r.name: r.payload_sha256 for r in self._builder.stage_reports(build_id)}
        for leg, live in (
            (self._lexical.spec.name, self._lexical.payload_sha256(build_id)),
            (self._dense.spec.name, self._dense.payload_sha256(build_id)),
        ):
            if committed.get(leg) is None or live != committed[leg]:
                raise ContractError(
                    ErrorCode.INDEX_STALE,
                    "index content differs from the content validated with the build",
                    {"build_id": build_id, "leg": leg},
                )
        return members

    @staticmethod
    def _leg(name: str, run: Callable[[], list[RankedCandidate]]) -> list[RankedCandidate]:
        try:
            return run()
        except ContractError:
            raise
        except Exception as exc:  # backend outage: a system failure, never a knowledge gap
            raise ContractError(
                ErrorCode.RETRIEVER_UNAVAILABLE,
                "a required retrieval leg failed",
                {"leg": name, "error": type(exc).__name__},
            ) from None

    def _deadline(self, plan: RetrievalPlan, started: float, mark: float, leg: str) -> float:
        now = self._clock()
        if (now - started) * 1000 > plan.deadline_ms:
            raise ContractError(
                ErrorCode.RETRIEVER_UNAVAILABLE,
                "the retrieval deadline was exceeded",
                {"leg": leg, "deadline_ms": plan.deadline_ms},
            )
        return (now - mark) * 1000

    @staticmethod
    def _recheck(
        candidate: RankedCandidate,
        plan: RetrievalPlan,
        members: dict[str, IndexedChunkRef],
        authorized: dict[str, IndexedChunkRef],
    ) -> RankedCandidate:
        """No candidate leaves a leg unless it is an authorized member of the plan's build,
        and every provenance field it carries agrees with that SC10 record (PR #5 R03).

        Policy for the optional SC16 fields: ``scope_ids`` must equal the member's
        ``allowed_scope_ids`` exactly (absent only if the member has none);
        ``span_locator`` may be absent, otherwise it must be one of the member's
        ``span_refs``; ``index_ref_id`` may be absent, otherwise it must equal the member's
        ``index_entry_id``. The returned candidate is rebuilt from the trusted record: only
        the leg's score kind, score, rank and pass come from the leg."""
        if candidate.build_id != plan.build_id or candidate.pass_no != plan.pass_no:
            raise ContractError(ErrorCode.CANDIDATE_BUILD_MISMATCH, "candidate from another build")
        ref = members.get(candidate.chunk_id)
        if ref is None or ref.source_variant_id != candidate.source_variant_id:
            raise ContractError(
                ErrorCode.EVIDENCE_PROVENANCE_INVALID,
                "candidate does not resolve to a validated membership record",
                {"chunk_id": candidate.chunk_id},
            )
        if candidate.chunk_id not in authorized:
            raise ContractError(
                ErrorCode.AUTH_DENIED, "a leg returned a chunk outside the authorized scope"
            )
        if (
            candidate.scope_ids != ref.allowed_scope_ids
            or (
                candidate.span_locator is not None
                and candidate.span_locator not in (ref.span_refs or ())
            )
            or (candidate.index_ref_id is not None and candidate.index_ref_id != ref.index_entry_id)
        ):
            raise ContractError(
                ErrorCode.EVIDENCE_PROVENANCE_INVALID,
                "candidate provenance differs from its validated membership record",
                {"chunk_id": candidate.chunk_id, "score_kind": candidate.score_kind.value},
            )
        return RankedCandidate(
            build_id=ref.build_id,
            chunk_id=ref.chunk_id,
            source_variant_id=ref.source_variant_id,
            score_kind=candidate.score_kind,
            score=candidate.score,
            rank=candidate.rank,
            pass_no=candidate.pass_no,
            span_locator=candidate.span_locator,
            scope_ids=ref.allowed_scope_ids,
            index_ref_id=ref.index_entry_id,
        )

    def _hit(
        self,
        item: RankedCandidate,
        ref: IndexedChunkRef,
        by_leg: dict[tuple[ScoreKind, str], RankedCandidate],
    ) -> RetrievalHit:
        chunk = self._chunker.get_chunk(ref.chunk_id)
        if chunk_identity(chunk) != ref.chunk_id or chunk.source_variant_id != (
            ref.source_variant_id
        ):
            raise ContractError(
                ErrorCode.EVIDENCE_PROVENANCE_INVALID,
                "stored chunk does not match its membership record",
                {"chunk_id": ref.chunk_id},
            )
        return RetrievalHit(
            rank=item.rank,
            build_id=ref.build_id,
            chunk_id=ref.chunk_id,
            chunkset_id=chunk.chunkset_id,
            source_variant_id=ref.source_variant_id,
            index_namespace=ref.index_namespace,
            scope_role=ref.scope_role,
            allowed_scope_ids=ref.allowed_scope_ids or (),
            span_refs=ref.span_refs or (),
            text=chunk.text,
            text_sha256=chunk.text_sha256,
            fused=item,
            lexical=by_leg.get((ScoreKind.BM25, item.chunk_id)),
            dense=by_leg.get((ScoreKind.DENSE, item.chunk_id)),
        )
