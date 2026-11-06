"""An in-memory exploratory index and retriever over QA-indexable sources.

The BM25 stage, the dense stage and RRF are the baseline's own code, so these runs measure the
baseline. What differs is only the membership: it has no build record and no admission, its
namespace is not a registered one, and a chunk here can never resolve as a candidate or an official
chunk. Index inputs run through ``ContactMaskingPolicy`` as in a corpus build.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal, cast

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import content_id
from sarag.contracts.locators import PdfLocator, TypedLocator
from sarag.domain.index.builds import VersionedModelSpec, input_policy_pin
from sarag.domain.index.chunking import plan_units
from sarag.domain.knowledge.contacts import ContactMaskingPolicy, published_contacts
from sarag.domain.knowledge.models import CanonicalBlock, CanonicalDocument, TableContextSpec
from sarag.domain.retrieval.dense import DenseStage, EmbeddingPort, unit_vector
from sarag.domain.retrieval.fusion import rrf_fuse
from sarag.domain.retrieval.lexical import Bm25Stage
from sarag.domain.retrieval.models import (
    Bm25Params,
    DenseBackend,
    RetrievalDiagnostics,
    RetrievalHit,
    RetrievalPlan,
    RetrievalResult,
    RrfParams,
    ScopeFilter,
)
from sarag.domain.retrieval.tokenizer import VietnameseTokenizer

EXPLORATORY_NAMESPACE = "exploratory-not-admitted"
EXPLORATORY_ROLE = "EXPLORATORY_NOT_ADMITTED"
# Same values as the fixed baseline profile (``baseline_retrieval_config``).
BM25_K = 50
DENSE_K = 50
TOP_K = 10
# PROTOCOL_PARAM_NOT_PINNED: the protocol says "fixed-size chunks" and gives no size. This is the
# project's own ``ChunkConfig.max_chars``, so E0 and E1 chunks have the same upper bound.
FIXED_CHUNK_CHARS = 1200
FIXED_CHUNK_OVERLAP = 0


class ChunkerKind(StrEnum):
    FIXED_SIZE = "FIXED_SIZE"  # E0
    STRUCTURE_AWARE_SPLIT = "STRUCTURE_AWARE_SPLIT"  # E1, E2


class RetrievalMode(StrEnum):
    DENSE_ONLY = "DENSE_ONLY"  # E0, E1
    HYBRID_RRF = "HYBRID_RRF"  # E2


@dataclass(frozen=True)
class ExploratoryChunk:
    chunk_id: str
    source_id: str
    source_variant_id: uuid.UUID
    scope_id: uuid.UUID
    text: str
    locators: tuple[TypedLocator, ...]
    publisher: str | None = None

    @property
    def page_number(self) -> int | None:
        return next((x.page for x in self.locators if isinstance(x, PdfLocator)), None)


def _chunk(
    kind: ChunkerKind,
    source_id: str,
    variant: uuid.UUID,
    scope: uuid.UUID,
    ordinal: int,
    text: str,
    locators: Iterable[TypedLocator],
    publisher: str | None,
) -> ExploratoryChunk:
    identity = content_id(
        "exploratory_chunk",
        {"kind": kind.value, "variant": str(variant), "ordinal": ordinal, "text": text},
    )
    return ExploratoryChunk(
        identity, source_id, variant, scope, text, tuple(dict.fromkeys(locators)), publisher
    )


def fixed_size_chunks(
    blocks: Sequence[CanonicalBlock],
    source_id: str,
    variant: uuid.UUID,
    scope: uuid.UUID,
    *,
    publisher: str | None = None,
    size: int = FIXED_CHUNK_CHARS,
    overlap: int = FIXED_CHUNK_OVERLAP,
) -> list[ExploratoryChunk]:
    """E0: windows over the document text, blind to structure. A cut may fall inside a table."""
    if not 0 <= overlap < size:
        raise ValueError("overlap must be smaller than the window")
    text = ""
    spans: list[tuple[int, int, TypedLocator]] = []
    for block in blocks:
        start = len(text)
        text += block.text + "\n"
        spans.append((start, len(text), block.locator))
    chunks = []
    for ordinal, start in enumerate(range(0, len(text), size - overlap)):
        window = text[start : start + size]
        if not window.strip():
            continue
        end = start + len(window)
        locators = [loc for low, high, loc in spans if low < end and start < high]
        chunks.append(
            _chunk(
                ChunkerKind.FIXED_SIZE,
                source_id,
                variant,
                scope,
                ordinal,
                window,
                locators,
                publisher,
            )
        )
    return chunks


def _grid_complete(table: TableContextSpec) -> bool:
    covered = {
        (r, c)
        for cell in table.cells
        for r in range(cell.row_index, cell.row_index + cell.rowspan)
        for c in range(cell.col_index, cell.col_index + cell.colspan)
    }
    dims = table.grid_dimensions
    return all((r, c) in covered for r in range(dims.rows) for c in range(dims.cols))


def structure_chunks(
    document: CanonicalDocument,
    source_id: str,
    variant: uuid.UUID,
    scope: uuid.UUID,
    max_chars: int,
    *,
    publisher: str | None = None,
) -> list[ExploratoryChunk]:
    """E1/E2: the units of the project's structure-aware chunker, oversized blocks split."""

    def measurable(block: CanonicalBlock) -> CanonicalBlock:
        table = block.table_context
        if table is None or not _grid_complete(table):
            return block.model_copy(update={"table_context": None})
        return block

    units = plan_units(
        document,
        [measurable(b) for b in document.blocks],
        lambda _: True,
        max_chars,
        split_oversized=True,
    )
    return [
        _chunk(
            ChunkerKind.STRUCTURE_AWARE_SPLIT,
            source_id,
            variant,
            scope,
            ordinal,
            unit.text,
            unit.locators,
            publisher,
        )
        for ordinal, unit in enumerate(units)
    ]


@dataclass(frozen=True)
class _Member:
    source_variant_id: uuid.UUID
    allowed_scope_ids: tuple[uuid.UUID, ...]


class ExploratoryIndex:
    """One chunk set under one embedding model: the BM25 and dense stages hold their data per id."""

    def __init__(
        self,
        chunks: Sequence[ExploratoryChunk],
        embedder: EmbeddingPort,
        *,
        dense_backend: DenseBackend,
    ) -> None:
        self.chunks = {c.chunk_id: c for c in chunks}
        if len(self.chunks) != len(chunks):
            raise ValueError("two chunks share an identity")
        self.policy = ContactMaskingPolicy()
        self.tokenizer = VietnameseTokenizer()
        self.embedder = embedder
        self.model: VersionedModelSpec = embedder.spec
        self.dense_backend: DenseBackend = dense_backend
        self.index_id = content_id(
            "exploratory_index",
            {
                "chunks": sorted(self.chunks),
                "model": self.model.model_dump(mode="json"),
                "policy": input_policy_pin(self.policy),
                "tokenizer": self.tokenizer.tokenizer_id,
            },
        )
        self.lexical = Bm25Stage(self.tokenizer, self.policy)
        self.dense = DenseStage(embedder, self.policy)
        stage_input = cast(Any, list(self.chunks.values()))
        self.lexical.stage(self.index_id, stage_input)
        self.dense.stage(self.index_id, stage_input)
        self.members = {
            c.chunk_id: _Member(c.source_variant_id, (c.scope_id,)) for c in self.chunks.values()
        }
        self.scope = ScopeFilter(
            scope_ids=sorted({c.scope_id for c in self.chunks.values()}), roles=[EXPLORATORY_ROLE]
        )


class ExploratoryRetriever:
    """Duck-types the search of ``BaselineHybridRetriever`` for the answer service."""

    def __init__(
        self,
        index: ExploratoryIndex,
        mode: RetrievalMode,
        principals: Collection[str],
        *,
        experiment: Literal["E0", "E1", "E2"],
    ) -> None:
        self._index = index
        self._mode = mode
        self._principals = frozenset(principals)
        self.experiment = experiment
        self.profile_id = f"EXPLORATORY_{experiment}_{mode.value}"
        self.config_hash = content_id(
            "exploratory_retrieval",
            {
                "profile": self.profile_id,
                "index": index.index_id,
                "bm25": Bm25Params().model_dump(mode="json"),
                "rrf": RrfParams().model_dump(mode="json"),
                "bm25_k": BM25_K,
                "dense_k": DENSE_K,
                "top_k": TOP_K,
            },
        )

    @property
    def build_id(self) -> str:
        """Not a build: the identity of this exploratory index, in the shape citations expect."""
        return self._index.index_id

    @property
    def model(self) -> VersionedModelSpec:
        return self._index.model

    def disclosed(self, hit: RetrievalHit) -> Collection[str]:
        """Addresses this chunk's own source published as a point of contact."""
        chunk = self._index.chunks[hit.chunk_id]
        return published_contacts(chunk.text, chunk.publisher)

    def search(self, request: Mapping[str, Any]) -> RetrievalResult:
        started = time.perf_counter()
        if request["principal_id"] not in self._principals:
            raise ContractError(ErrorCode.AUTH_DENIED, "this principal has no research access")
        if request["build_id"] != self.build_id:
            raise ContractError(ErrorCode.BUILD_NOT_AVAILABLE, "another exploratory index")
        index = self._index
        query = index.policy.apply(str(request["query"]))
        plan = RetrievalPlan(
            plan_id=uuid.uuid4(),
            query_id=uuid.uuid4(),
            build_id=self.build_id,
            config_hash=self.config_hash,
            scope_ceiling=index.scope,
            pass_no=1,
            bm25_k=BM25_K,
            dense_k=DENSE_K,
            retry_remaining=0,
            deadline_ms=30_000,
        )
        authorized = cast(Any, index.members)
        lexical = []
        if self._mode is RetrievalMode.HYBRID_RRF:
            terms = index.tokenizer.terms(query)
            if not terms:
                raise ContractError(ErrorCode.INPUT_INVALID, "the query has no searchable terms")
            lexical = index.lexical.search(plan, terms, authorized, Bm25Params())
        model = index.model
        raw = index.embedder.embed([index.policy.apply(model.query_prefix + query)])[0]
        dense = index.dense.search(plan, unit_vector(raw, model), model, authorized)
        fused = rrf_fuse(plan, self.config_hash, RrfParams(), lexical, dense, TOP_K)
        by_lexical = {c.chunk_id: c for c in lexical}
        by_dense = {c.chunk_id: c for c in dense}
        hits = tuple(
            RetrievalHit(
                rank=item.rank,
                build_id=self.build_id,
                chunk_id=item.chunk_id,
                chunkset_id=index.index_id,
                source_variant_id=item.source_variant_id,
                index_namespace=EXPLORATORY_NAMESPACE,
                scope_role=EXPLORATORY_ROLE,
                allowed_scope_ids=(index.chunks[item.chunk_id].scope_id,),
                span_refs=index.chunks[item.chunk_id].locators,
                text=index.chunks[item.chunk_id].text,
                text_sha256=hashlib.sha256(
                    index.chunks[item.chunk_id].text.encode("utf-8")
                ).hexdigest(),
                fused=item,
                lexical=by_lexical.get(item.chunk_id),
                dense=by_dense.get(item.chunk_id),
            )
            for item in fused.items
        )
        return RetrievalResult(
            plan=plan,
            hits=hits,
            diagnostics=RetrievalDiagnostics(
                experiment=self.experiment,
                method="BM25+DENSE+RRF" if self._mode is RetrievalMode.HYBRID_RRF else "DENSE_ONLY",
                profile_id=self.profile_id,
                retrieval_config_hash=self.config_hash,
                build_config_hash=self.build_id,
                tokenizer_id=index.tokenizer.tokenizer_id,
                model=model,
                dense_backend=index.dense_backend,
                rrf_k=RrfParams().k,
                members=len(index.members),
                authorized_members=len(index.members),
                lexical_candidates=len(lexical),
                dense_candidates=len(dense),
                overlap=len(set(by_lexical) & set(by_dense)),
                fused_candidates=len(fused.items),
                returned=len(hits),
                elapsed_ms={"total": (time.perf_counter() - started) * 1000},
            ),
        )
