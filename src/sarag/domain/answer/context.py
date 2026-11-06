"""Deterministic context assembly from authorized retrieval hits (PC15 baseline subset).

Hits are taken in retrieval rank order. Each must belong to the plan's build and scope
(it already passed the M2B gates; this re-check keeps the context boundary self-standing).
Duplicates are dropped: the same NFC-normalized text, or the same variant and spans.
Each item is cut to ``max_item_tokens`` and items are added while the total stays within
``max_context_tokens``. Retrieved text is data: it is never interpreted here, and the
prompt renders it inside escaped evidence blocks (``prompt.py``).
"""

from __future__ import annotations

import hashlib
import unicodedata
import uuid
from collections.abc import Callable, Collection

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.domain.answer.models import ContextConfig, ContextItem, ContextPack, EvidenceAtom
from sarag.domain.knowledge.contacts import mask_person_contacts
from sarag.domain.retrieval.models import RetrievalHit, RetrievalResult


def count_tokens(text: str) -> int:
    """``whitespace-v1``: whitespace-separated words, a model-independent proxy."""
    return len(text.split())


def truncate_tokens(text: str, limit: int) -> tuple[str, bool]:
    words = text.split()
    if len(words) <= limit:
        return text, False
    return " ".join(words[:limit]) + "…", True  # the mark joins the last word


def evidence_id(build_id: str, chunk_id: str) -> uuid.UUID:
    """Stable UUIDv4-shaped ID of a chunk as evidence of one build (SC17 ``evidence_id``)."""
    digest = hashlib.sha256(f"sarag-evidence-v1:{build_id}:{chunk_id}".encode()).digest()
    return uuid.UUID(bytes=digest[:16], version=4)


def assemble(
    result: RetrievalResult,
    config: ContextConfig,
    disclosed: Callable[[RetrievalHit], Collection[str]] | None = None,
) -> ContextPack:
    """``disclosed`` names the addresses a hit's own source published as a contact (none here by
    default, so the default output is unchanged)."""
    plan = result.plan
    scope = plan.effective_scope
    items: list[ContextItem] = []
    seen_text: set[str] = set()
    seen_spans: set[tuple[str, str]] = set()
    total = duplicates = dropped = 0
    for hit in result.hits:
        _check(hit, plan.build_id, set(scope.scope_ids), set(scope.roles))
        text_key = hashlib.sha256(
            unicodedata.normalize("NFC", hit.text).strip().encode("utf-8")
        ).hexdigest()
        span_key = (str(hit.source_variant_id), repr(hit.span_refs))
        if text_key in seen_text or span_key in seen_spans:
            duplicates += 1
            continue
        if len(items) >= config.max_items:
            dropped += 1
            continue
        room = min(config.max_item_tokens, config.max_context_tokens - total)
        if room < config.min_item_tokens:
            dropped += 1
            continue
        # Evidence leaves the system from here (prompt, citation): a person-named address does not.
        shown = disclosed(hit) if disclosed is not None else ()
        text, truncated = truncate_tokens(mask_person_contacts(hit.text, disclosed=shown), room)
        tokens = count_tokens(text)
        seen_text.add(text_key)
        seen_spans.add(span_key)
        total += tokens
        items.append(
            ContextItem(
                label=f"E{len(items) + 1}",
                atom=EvidenceAtom(
                    evidence_id=evidence_id(hit.build_id, hit.chunk_id),
                    build_id=hit.build_id,
                    chunk_id=hit.chunk_id,
                    source_variant_id=hit.source_variant_id,
                    locator=hit.span_refs[0],
                    quoted_span=text,
                    scope_id=hit.allowed_scope_ids[0] if hit.allowed_scope_ids else None,
                ),
                retrieval_rank=hit.rank,
                span_refs=hit.span_refs,
                allowed_scope_ids=hit.allowed_scope_ids,
                tokens=tokens,
                truncated=truncated,
            )
        )
    return ContextPack(
        build_id=plan.build_id,
        items=tuple(items),
        config=config,
        total_tokens=total,
        duplicates_dropped=duplicates,
        budget_dropped=dropped,
    )


def _check(hit: RetrievalHit, build_id: str, scopes: set[object], roles: set[str]) -> None:
    if (
        hit.build_id != build_id
        or hit.scope_role not in roles
        or not set(hit.allowed_scope_ids) & scopes
        or not hit.span_refs
    ):
        raise ContractError(
            ErrorCode.EVIDENCE_PROVENANCE_INVALID,
            "a retrieval hit is outside the plan's build or scope",
            {"chunk_id": hit.chunk_id},
        )
