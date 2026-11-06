"""PC14 fusion: Reciprocal Rank Fusion over the BM25 and dense legs of one plan.

``rrf(d) = sum over legs containing d of 1 / (k + rank_leg(d))``, with the versioned ``k``.
Only ranks are fused; raw BM25 and cosine scores are kept as stage scores and never
combined. Sums are exact fractions, so ties are exact and ordering is deterministic:
higher RRF first, then ``chunk_id``. Candidates are deduplicated by (build_id, chunk_id).
"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.domain.retrieval.models import (
    CandidateSet,
    RankedCandidate,
    RetrievalPlan,
    RrfParams,
    ScoreKind,
)


def _check_leg(leg: Sequence[RankedCandidate], kind: ScoreKind) -> None:
    if any(c.score_kind is not kind for c in leg):
        raise ValueError(f"{kind} leg holds a candidate of another score kind")
    if [c.rank for c in leg] != list(range(1, len(leg) + 1)):
        raise ValueError(f"{kind} leg ranks must be 1..n in order")
    if len({c.chunk_id for c in leg}) != len(leg):
        raise ValueError(f"{kind} leg holds a chunk twice")


def rrf_fuse(
    plan: RetrievalPlan,
    config_hash: str,
    params: RrfParams,
    lexical: Sequence[RankedCandidate],
    dense: Sequence[RankedCandidate],
    evidence_budget: int,
) -> CandidateSet:
    if config_hash != plan.config_hash:
        raise ContractError(
            ErrorCode.CONFIG_MISMATCH, "fusion config differs from the retrieval plan"
        )
    for candidate in (*lexical, *dense):
        if candidate.build_id != plan.build_id or candidate.pass_no != plan.pass_no:
            raise ContractError(
                ErrorCode.CANDIDATE_BUILD_MISMATCH,
                "a candidate does not belong to the plan's build and pass",
                {"plan_build_id": plan.build_id, "candidate_build_id": candidate.build_id},
            )
    _check_leg(lexical, ScoreKind.BM25)
    _check_leg(dense, ScoreKind.DENSE)

    fused: dict[str, Fraction] = {}
    first: dict[str, RankedCandidate] = {}
    for leg in (lexical, dense):
        for c in leg:
            seen = first.setdefault(c.chunk_id, c)
            if (seen.source_variant_id, seen.scope_ids, seen.index_ref_id) != (
                c.source_variant_id,
                c.scope_ids,
                c.index_ref_id,
            ):
                raise ContractError(
                    ErrorCode.EVIDENCE_PROVENANCE_INVALID,
                    "legs disagree on the provenance of a chunk",
                    {"chunk_id": c.chunk_id},
                )
            fused[c.chunk_id] = fused.get(c.chunk_id, Fraction(0)) + Fraction(1, params.k + c.rank)
    order = sorted(fused, key=lambda cid: (-fused[cid], cid))
    items = tuple(
        RankedCandidate(
            build_id=plan.build_id,
            chunk_id=cid,
            source_variant_id=first[cid].source_variant_id,
            score_kind=ScoreKind.RRF,
            score=float(fused[cid]),
            rank=rank,
            pass_no=plan.pass_no,
            scope_ids=first[cid].scope_ids,
        )
        for rank, cid in enumerate(order, start=1)
    )
    return CandidateSet(
        build_id=plan.build_id,
        items=items,
        stage_scores=(*lexical, *dense),
        evidence_budget=evidence_budget,
    )
