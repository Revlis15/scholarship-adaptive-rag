"""Pipeline chunkers: fixed-size, recursive and section-aware, over parsed segments.

A ``Segment`` is one parsed block (paragraph, heading, table, ...) with the locator the
parser assigned in the original document. Every chunk keeps the locators of all segments
it covers, so a citation can always point back to the source page / HTML element.

The V3.2 contract chunker (``sarag.domain.index.chunking.StructureAwareChunker``) stays the
implementation for admitted CANDIDATE_BUILD indexes; these chunkers serve experiments.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from sarag.contracts.ids import content_id, sha256_hex
from sarag.pipeline.config import ChunkingConfig


@dataclass(frozen=True)
class Segment:
    text: str
    locator: dict[str, Any]
    kind: str = "paragraph"
    section_path: tuple[str, ...] = ()
    # Exact source locators of an imported sanitized document (block, then its cells), kept
    # alongside the citation ``locator`` (C3). Empty for parsed PDF/HTML.
    source_locators: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class PipelineChunk:
    chunk_id: str
    document_id: str
    ordinal: int
    text: str
    locators: list[dict[str, Any]]
    section_path: tuple[str, ...]
    chunking_hash: str
    parser_key: str
    text_sha256: str = field(default="")
    source_locators: list[dict[str, Any]] | None = None

    def to_json(self) -> dict[str, Any]:
        extra = {"source_locators": self.source_locators} if self.source_locators else {}
        return {
            **extra,
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "ordinal": self.ordinal,
            "text": self.text,
            "text_sha256": self.text_sha256,
            "locators": self.locators,
            "section_path": list(self.section_path),
            "chunking_hash": self.chunking_hash,
            "parser_key": self.parser_key,
        }


class Chunker(Protocol):
    config: ChunkingConfig

    def chunk(
        self, document_id: str, parser_key: str, segments: Sequence[Segment]
    ) -> list[PipelineChunk]: ...


@dataclass
class _Piece:
    """A run of text from one segment (``seg`` indexes the segment list)."""

    text: str
    seg: int


def _pieces_split(text: str, seg: int, separators: Sequence[str], size: int) -> list[_Piece]:
    """Recursively split ``text`` at the coarsest separator until each piece fits ``size``."""
    if len(text) <= size:
        return [_Piece(text, seg)] if text.strip() else []
    for i, sep in enumerate(separators):
        if sep in text:
            parts = text.split(sep)
            out: list[_Piece] = []
            for j, part in enumerate(parts):
                piece = part + (sep if j < len(parts) - 1 else "")
                out.extend(_pieces_split(piece, seg, separators[i + 1 :], size))
            return out
    return [_Piece(text[k : k + size], seg) for k in range(0, len(text), size)]  # hard cut


class _Base:
    strategy = ""

    def __init__(self, config: ChunkingConfig) -> None:
        if config.strategy != self.strategy:
            raise ValueError(f"{type(self).__name__} needs strategy {self.strategy}")
        self.config = config

    def _make(
        self,
        document_id: str,
        parser_key: str,
        pieces: list[list[_Piece]],
        segments: Sequence[Segment],
    ) -> list[PipelineChunk]:
        chunks: list[PipelineChunk] = []
        chunking_hash = self.config.config_hash
        for group in pieces:
            text = "".join(p.text for p in group).strip()
            if not text:
                continue
            ordinal = len(chunks)
            seg_ids = sorted({p.seg for p in group})
            locators = [segments[i].locator for i in seg_ids]
            sources = [loc for i in seg_ids for loc in segments[i].source_locators]
            section = segments[seg_ids[0]].section_path
            text_sha = sha256_hex(text.encode("utf-8"))
            identity: dict[str, Any] = {
                "document_id": document_id,
                "parser_key": parser_key,
                "chunking_hash": chunking_hash,
                "ordinal": ordinal,
                "text_sha256": text_sha,
                "locators": locators,
            }
            if sources:  # only imported documents: earlier chunk IDs stay unchanged
                identity["source_locators"] = sources
            chunk_id = content_id("pipeline_chunk", identity)
            chunks.append(
                PipelineChunk(
                    chunk_id=chunk_id,
                    document_id=document_id,
                    ordinal=ordinal,
                    text=text,
                    locators=locators,
                    section_path=section,
                    chunking_hash=chunking_hash,
                    parser_key=parser_key,
                    text_sha256=text_sha,
                    source_locators=sources or None,
                )
            )
        return chunks

    def _pack(self, pieces: list[_Piece]) -> list[list[_Piece]]:
        """Greedy packing of pieces up to ``size_chars`` with a tail overlap."""
        size, overlap = self.config.size_chars, self.config.overlap_chars
        groups: list[list[_Piece]] = []
        current: list[_Piece] = []
        length = 0
        for piece in pieces:
            if current and length + len(piece.text) > size:
                groups.append(current)
                tail: list[_Piece] = []
                kept = 0
                for prev in reversed(current):
                    if kept + len(prev.text) > overlap:
                        break
                    tail.insert(0, prev)
                    kept += len(prev.text)
                current, length = tail, kept
            current.append(piece)
            length += len(piece.text)
        if current:
            groups.append(current)
        return groups


class FixedSizeChunker(_Base):
    """Windows of ``size_chars`` over the concatenated text, stepping ``size - overlap``."""

    strategy = "fixed_size"

    def chunk(
        self, document_id: str, parser_key: str, segments: Sequence[Segment]
    ) -> list[PipelineChunk]:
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
        size, step = self.config.size_chars, self.config.size_chars - self.config.overlap_chars
        groups: list[list[_Piece]] = []
        for start in range(0, len(text), step):
            window = text[start : start + size]
            segs = owners[start : start + size]
            groups.append(
                [_Piece(window, segs[0])] + [_Piece("", s) for s in sorted(set(segs[1:]))]
            )
            if start + size >= len(text):
                break
        return self._make(document_id, parser_key, groups, segments)


class RecursiveChunker(_Base):
    """Split at paragraph, line, sentence, word boundaries; pack up to ``size_chars``."""

    strategy = "recursive"

    def chunk(
        self, document_id: str, parser_key: str, segments: Sequence[Segment]
    ) -> list[PipelineChunk]:
        pieces: list[_Piece] = []
        for i, seg in enumerate(segments):
            split = _pieces_split(
                seg.text.strip() + "\n\n", i, self.config.separators, self.config.size_chars
            )
            pieces.extend(split)
        return self._make(document_id, parser_key, self._pack(pieces), segments)


class SectionAwareChunker(_Base):
    """Never crosses a section boundary; a table segment is kept whole when it fits."""

    strategy = "section_aware"

    def chunk(
        self, document_id: str, parser_key: str, segments: Sequence[Segment]
    ) -> list[PipelineChunk]:
        groups: list[list[_Piece]] = []
        section: list[_Piece] = []
        current_path: tuple[str, ...] | None = None
        for i, seg in enumerate(segments):
            if current_path is not None and seg.section_path != current_path:
                groups.extend(self._pack(section))
                section = []
            current_path = seg.section_path
            body = seg.text.strip()
            if not body:
                continue
            if seg.kind == "table" and len(body) <= self.config.size_chars:
                groups.extend(self._pack(section))
                section = []
                groups.append([_Piece(body, i)])
                continue
            section.extend(
                _pieces_split(body + "\n\n", i, self.config.separators, self.config.size_chars)
            )
        groups.extend(self._pack(section))
        return self._make(document_id, parser_key, groups, segments)


def make_chunker(config: ChunkingConfig) -> Chunker:
    kinds: dict[str, type[_Base]] = {
        "fixed_size": FixedSizeChunker,
        "recursive": RecursiveChunker,
        "section_aware": SectionAwareChunker,
    }
    return kinds[config.strategy](config)  # type: ignore[return-value]
