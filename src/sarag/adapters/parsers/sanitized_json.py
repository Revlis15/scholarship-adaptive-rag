"""Sanitized JSON importer (C3, ELT_INTEGRATION_SPEC): imports an owner-approved sanitized
derivative as it is, never through a fake HTML or PDF rendering.

Profile ``synthetic-json-v1`` (the profile of ``ELT_SYNTHETIC_ACCEPTANCE_CASES.jsonl``)::

    {"document_id": "<source ID>", "edition": "<edition>",
     "blocks": [{"text": "...", "kind": "paragraph|heading|list|table|footnote",
                 "locator": <locator>, "section_path": ["..."],
                 "cells": [{"row": 0, "column": 0, "text": "...", "locator": <locator>}]}]}

    <locator> = {"kind": "pdf", "page": 1, "bbox": [x0, top, x1, bottom],
                 "unit": "pdf_points", "table": 1, "row": 0, "column": 0}   (unit..column optional)
              | {"kind": "html", "element_path": "/html/body/..."}

Every object is closed (unknown fields are refused) and bounded. Lineage: the payload's
``document_id`` and ``edition`` must be exactly the approved document's, so equal bytes cannot be
imported under another source (no cross-source citation). Locators: page/bbox are kept as given in
``source_locators`` (block first, then its cells: a lossless round trip) and converted to the
citation contract (``sarag.contracts.locators``) for the answer path; a bbox must be finite,
non-negative and monotonic. A failure is ``SanitizedRejected`` with a stable code, before
anything is cached or written.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from sarag.contracts.ids import content_id
from sarag.contracts.locators import HtmlLocator, PdfLocator

PROFILE = "synthetic-json-v1"
MAX_BLOCKS = 20_000
MAX_CELLS = 200
MAX_TEXT = 20_000
_CLOSED = ConfigDict(frozen=True, extra="forbid", strict=True)


class SanitizedRejected(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# Kept exactly as given (int or float); finiteness and order are checked by the citation BBox.
Coord = Annotated[int | float, Field(ge=0)]


class PdfSourceLocator(BaseModel):
    model_config = _CLOSED

    kind: Literal["pdf"]
    page: int = Field(ge=1, le=100_000)
    bbox: tuple[Coord, Coord, Coord, Coord]
    unit: Literal["pdf_points"] | None = None
    table: int | None = Field(default=None, ge=1, le=100_000)
    row: int | None = Field(default=None, ge=0, le=1_000_000)
    column: int | None = Field(default=None, ge=0, le=10_000)


class HtmlSourceLocator(BaseModel):
    model_config = _CLOSED

    kind: Literal["html"]
    element_path: str = Field(min_length=1, max_length=1000, pattern=r"^/")


SourceLocator = Annotated[PdfSourceLocator | HtmlSourceLocator, Field(discriminator="kind")]


class Cell(BaseModel):
    model_config = _CLOSED

    row: int = Field(ge=0, le=1_000_000)
    column: int = Field(ge=0, le=10_000)
    text: str = Field(max_length=MAX_TEXT)
    locator: SourceLocator


class Block(BaseModel):
    model_config = _CLOSED

    text: str = Field(max_length=MAX_TEXT)
    locator: SourceLocator
    kind: Literal["paragraph", "heading", "list", "table", "footnote"] = "paragraph"
    section_path: tuple[str, ...] = Field(default=(), max_length=20)
    cells: tuple[Cell, ...] = Field(default=(), max_length=MAX_CELLS)


class SanitizedDocument(BaseModel):
    model_config = _CLOSED

    document_id: str = Field(min_length=1, max_length=200)
    edition: str = Field(min_length=1, max_length=200)
    blocks: tuple[Block, ...] = Field(min_length=1, max_length=MAX_BLOCKS)


def citation_locator(loc: PdfSourceLocator | HtmlSourceLocator, capture_ref: str) -> dict[str, Any]:
    """The citation form (``TypedLocator``); raises ``SanitizedRejected('DENY_LOCATOR')``."""
    try:
        if isinstance(loc, PdfSourceLocator):
            x0, top, x1, bottom = loc.bbox
            typed: PdfLocator | HtmlLocator = PdfLocator(
                page=loc.page, bbox={"x0": x0, "top": top, "x1": x1, "bottom": bottom}
            )
        else:
            typed = HtmlLocator(element_path=loc.element_path, capture_ref=capture_ref)
    except ValidationError:
        raise SanitizedRejected("DENY_LOCATOR") from None
    return typed.model_dump(mode="json")


class SanitizedJsonImporter:
    """A parser in the ELT sense (``parser_key`` covers id, version and profile), with an import
    step that needs the approved document's identity, so it is not a domain ``ParserAdapter``."""

    parser_id = "sanitized-json-importer"
    parser_version = "1"
    mimes = frozenset({"application/json"})
    profile = PROFILE

    @property
    def config_hash(self) -> str:
        return content_id(
            "pipeline_parser_config",
            {"profile": PROFILE, "max_blocks": MAX_BLOCKS, "max_cells": MAX_CELLS},
        )

    def sniff(self, data: bytes) -> bool:
        head = data[:64].lstrip()
        return head.startswith(b"{") and b"\x00" not in data[:4096]

    def import_segments(
        self, data: bytes, *, document_id: str, edition: str | None, capture_ref: str
    ) -> list[dict[str, Any]]:
        """Validated segments in document order, or ``SanitizedRejected``."""
        try:
            text = data.decode("utf-8")
            json.loads(text)  # plain JSON first (no NaN/Infinity tricks reach the model as JSON)
        except (UnicodeDecodeError, ValueError):
            raise SanitizedRejected("DENY_SCHEMA") from None
        try:
            doc = SanitizedDocument.model_validate_json(text)  # strict JSON mode
        except ValidationError as error:
            loc_error = any("locator" in (str(p) for p in e["loc"]) for e in error.errors())
            raise SanitizedRejected("DENY_LOCATOR" if loc_error else "DENY_SCHEMA") from None
        if doc.document_id != document_id or doc.edition != edition:
            raise SanitizedRejected("DENY_LINEAGE")
        segments: list[dict[str, Any]] = []
        for block in doc.blocks:
            sources = [block.locator, *(c.locator for c in block.cells)]
            for loc in sources:
                citation_locator(loc, capture_ref)  # every locator must be valid
            text = block.text.strip() or " | ".join(c.text.strip() for c in block.cells)
            segments.append(
                {
                    "text": text,
                    "kind": block.kind,
                    "locator": citation_locator(block.locator, capture_ref),
                    "section_path": list(block.section_path),
                    "source_locators": [
                        loc.model_dump(mode="json", exclude_none=True) for loc in sources
                    ],
                }
            )
        return segments
