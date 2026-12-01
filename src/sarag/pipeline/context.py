"""Context assembly: token budget, deduplication and provenance of the evidence items.

Prompting, generation and citation checks live in ``sarag.app.generation`` (prompt
``baseline-grounded-v1`` of ``sarag.domain.answer.prompt`` over the ``LLMPort``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sarag.domain.answer.context import count_tokens, truncate_tokens
from sarag.pipeline.chunkers import PipelineChunk
from sarag.pipeline.config import ContextConfig
from sarag.pipeline.retrieval import Hit


@dataclass(frozen=True)
class Evidence:
    label: str
    chunk_id: str
    document_id: str
    text: str
    locators: list[dict[str, Any]]
    truncated: bool


@dataclass
class ContextPack:
    evidence: list[Evidence]
    tokens: int
    dropped: list[str] = field(default_factory=list)  # chunk IDs left out (budget or duplicate)


def assemble_context(
    hits: Sequence[Hit], lookup: Callable[[str], PipelineChunk | None], config: ContextConfig
) -> ContextPack:
    seen: set[str] = set()
    evidence: list[Evidence] = []
    dropped: list[str] = []
    used = 0
    for hit in hits:
        chunk = lookup(hit.chunk_id)
        if chunk is None:
            dropped.append(hit.chunk_id)
            continue
        if config.dedupe and chunk.text_sha256 in seen:
            dropped.append(hit.chunk_id)
            continue
        if len(evidence) >= config.max_chunks or used >= config.token_budget:
            dropped.append(hit.chunk_id)
            continue
        text, truncated = truncate_tokens(chunk.text, config.token_budget - used)
        used += count_tokens(text)
        seen.add(chunk.text_sha256)
        evidence.append(
            Evidence(
                f"E{len(evidence) + 1}",
                chunk.chunk_id,
                chunk.document_id,
                text,
                chunk.locators,
                truncated,
            )
        )
    return ContextPack(evidence, used, dropped)


def assemble_context_batch(
    hits: Sequence[Hit],
    hydrate: Callable[[Sequence[str]], Mapping[str, PipelineChunk]],
    config: ContextConfig,
) -> ContextPack:
    """OPT-01: one ``hydrate`` call for all hits (in rank order), then the same selection as
    ``assemble_context``: rank, budget, deduplication and provenance are unchanged."""
    found = hydrate([h.chunk_id for h in hits])
    return assemble_context(hits, found.get, config)
