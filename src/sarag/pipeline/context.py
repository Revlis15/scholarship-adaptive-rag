"""Context assembly (token budget, dedup, provenance) and citation grounding checks.

Generation itself goes through the core ``LLMPort`` (``sarag.domain.answer.llm``) so any
provider adapter (OpenAI-compatible, Gemini later, the extractive test double) plugs in.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from sarag.domain.answer.context import count_tokens, truncate_tokens
from sarag.pipeline.chunkers import PipelineChunk
from sarag.pipeline.config import ContextConfig
from sarag.pipeline.retrieval import Hit

PROMPT_VERSIONS = {
    "grounded-v1": (
        "Trả lời chỉ dựa trên các đoạn <evidence>. Mỗi ý phải kèm nhãn nguồn dạng [E1]. "
        "Nếu bằng chứng không đủ, nói rõ là không tìm thấy trong nguồn."
    ),
}
_LABEL = re.compile(r"\[(E\d+)\]")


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


def build_prompt(question: str, pack: ContextPack, prompt_version: str) -> tuple[str, str]:
    """(system, user prompt) in the evidence-tag format the core test LLM also reads."""
    system = PROMPT_VERSIONS[prompt_version]
    blocks = "\n".join(f'<evidence id="{e.label}">\n{e.text}\n</evidence>' for e in pack.evidence)
    return system, f"{blocks}\n<question>\n{question}\n</question>"


def grounding_report(answer: str, pack: ContextPack) -> dict[str, Any]:
    """Which cited labels exist in the context; an answer citing an unknown label is ungrounded."""
    cited = sorted(set(_LABEL.findall(answer)))
    known = {e.label for e in pack.evidence}
    return {
        "cited": cited,
        "unknown": [c for c in cited if c not in known],
        "grounded": bool(cited) and all(c in known for c in cited),
    }
