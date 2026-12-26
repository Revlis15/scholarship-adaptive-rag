"""TokenWindowChunker (Stage B-R5, research profile GCP_RESEARCH_RP1; owner approval 16/12/2026).

Sliding windows over the BGE-M3 tokenization of a document, sized so that the exact text handed to the embedding model
fits ``max_input_tokens`` INCLUDING the special tokens (BGE-M3/XLM-R: <s> ... </s>, so 510 content tokens + 2), with
``overlap_tokens`` content tokens shared by consecutive windows.

Text and provenance follow FixedSizeChunker (the E004M control) exactly: the document text is the concatenation of the
stripped segment texts joined by "\n"; each character is owned by one segment; a chunk keeps the locators (and source
locators) of every segment its character span touches, via the same ``_Base._make`` (same chunk-ID recipe, ``strip``).
Window boundaries come from the tokenizer OFFSET MAPPING of the whole document (no decode / re-encode of token IDs):
a window is the source slice text[start of its first token : end of its last token]. The count is then re-checked on the
final chunk text (re-tokenized with special tokens, as the embedder sees it); a window that would exceed the limit is
shrunk one token at a time until it fits (deterministic). The product ChunkingConfig is not touched (no config hash of an
existing pipeline changes); this module carries its own configuration and chunking hash.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sarag.contracts.ids import content_id
from sarag.pipeline.chunkers import PipelineChunk, Segment, _Base, _Piece

TOKENIZER = ("BAAI/bge-m3", "57aacf8560157b7c1d4f771ce1a199877aeeec74")


@dataclass(frozen=True)
class TokenWindowConfig:
    tokenizer_id: str = TOKENIZER[0]
    tokenizer_revision: str = TOKENIZER[1]
    max_input_tokens: int = 512  # at the embedding input, special tokens included
    special_tokens: int = 2
    overlap_tokens: int = 64
    strategy: str = "token_window"

    def __post_init__(self) -> None:
        if not (0 <= self.overlap_tokens < self.content_tokens):
            raise ValueError("overlap_tokens must be smaller than the content window")

    @property
    def content_tokens(self) -> int:
        return self.max_input_tokens - self.special_tokens

    @property
    def config_hash(self) -> str:
        return content_id("pipeline_chunking", {
            "strategy": self.strategy, "tokenizer_id": self.tokenizer_id, "tokenizer_revision": self.tokenizer_revision,
            "max_input_tokens": self.max_input_tokens, "special_tokens": self.special_tokens,
            "overlap_tokens": self.overlap_tokens, "text": "stripped segments joined by \\n (as fixed_size)",
            "boundaries": "tokenizer offset mapping; final text re-checked with special tokens"})


@dataclass(frozen=True)
class Window:
    start: int  # character span in the document text
    end: int
    first_token: int  # content-token span [first_token, last_token) in the document tokenization
    last_token: int
    input_tokens: int  # tokens of the final (stripped) chunk text WITH special tokens


def document_text(segments: Sequence[Segment]) -> tuple[str, list[int]]:
    """Exactly FixedSizeChunker's text and character -> segment ownership."""
    owners: list[int] = []
    text = ""
    for i, seg in enumerate(segments):
        piece = seg.text.strip()
        if not piece:
            continue
        if text:
            text += "\n"
            owners.append(i)
        text += piece
        owners.extend([i] * len(piece))
    return text, owners


class TokenWindowChunker(_Base):
    strategy = "token_window"

    def __init__(self, config: TokenWindowConfig, tokenizer) -> None:
        super().__init__(config)  # type: ignore[arg-type]
        self.tokenizer = tokenizer

    def input_tokens(self, text: str) -> int:
        return len(self.tokenizer(text, add_special_tokens=True, truncation=False)["input_ids"])

    def windows(self, text: str) -> list[Window]:
        if not text.strip():
            return []
        enc = self.tokenizer(text, add_special_tokens=False, truncation=False, return_offsets_mapping=True)
        offs = [(s, e) for s, e in enc["offset_mapping"]]
        n, size, overlap = len(offs), self.config.content_tokens, self.config.overlap_tokens
        out: list[Window] = []
        i = 0
        while i < n:
            j = min(n, i + size)
            while True:
                spans = [(s, e) for s, e in offs[i:j] if e > s]
                start, end = (spans[0][0], spans[-1][1]) if spans else (offs[i][0], offs[i][0])
                count = self.input_tokens(text[start:end].strip())
                if count <= self.config.max_input_tokens or j - i <= 1:
                    break
                j -= 1  # deterministic shrink: the final text must fit the model input
            if count > self.config.max_input_tokens:
                raise ValueError("a single token window exceeds the model input")
            out.append(Window(start, end, i, j, count))
            if j >= n:
                break
            i = max(i + 1, j - overlap)
        return out

    def chunk(self, document_id: str, parser_key: str, segments: Sequence[Segment]) -> list[PipelineChunk]:
        text, owners = document_text(segments)
        groups: list[list[_Piece]] = []
        for w in self.windows(text):
            segs = owners[w.start:w.end]
            if not segs:
                continue
            groups.append([_Piece(text[w.start:w.end], segs[0])] + [_Piece("", s) for s in sorted(set(segs[1:]))])
        return self._make(document_id, parser_key, groups, segments)
