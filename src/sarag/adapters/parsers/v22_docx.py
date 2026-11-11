"""Conservative OOXML DOCX extraction for the isolated V2.2 C2 staging loader.

No pagination is fabricated: Word reflows pages. Tables, tracked changes and
non-text objects remain CRITICAL HOLD until a reviewer verifies their contents.
Only word/document.xml is read; app data, comments and relationships are ignored.
"""

from __future__ import annotations

import io
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from sarag.contracts.ids import content_id
from sarag.contracts.locators import DocxLocator
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.normalization import TEXT_NORMALIZATION
from sarag.domain.knowledge.ports import BlockDraft, Extraction

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class V22DocxParserAdapter:
    parser_id = "v22-docx-ooxml-conservative"
    parser_version = "1"
    mimes = frozenset({"application/vnd.openxmlformats-officedocument.wordprocessingml.document"})

    @property
    def config_hash(self) -> str:
        return content_id(
            "parser_config",
            {
                "parser_id": self.parser_id,
                "parser_version": self.parser_version,
                "text_normalization": TEXT_NORMALIZATION,
            },
        )

    def sniff(self, data: bytes) -> bool:
        if not data.startswith(b"PK"):
            return False
        try:
            with ZipFile(io.BytesIO(data)) as zf:
                return "word/document.xml" in zf.namelist()
        except BadZipFile:
            return False

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        findings: list[Finding] = []
        blocks: list[BlockDraft] = []
        try:
            with ZipFile(io.BytesIO(data)) as zf:
                document = ET.fromstring(zf.read("word/document.xml"))
        except (BadZipFile, KeyError, ET.ParseError):
            return Extraction(
                blocks=[],
                findings=[
                    Finding(
                        code="DOCX_PACKAGE_UNVERIFIED",
                        severity=Severity.CRITICAL,
                        message="OOXML word/document.xml missing or malformed",
                        locator=DocxLocator(body_block_index=1),
                    )
                ],
            )
        body = document.find(W + "body")
        if body is None:
            return Extraction(
                blocks=[],
                findings=[
                    Finding(
                        code="DOCX_BODY_MISSING",
                        severity=Severity.CRITICAL,
                        message="No Word body in source",
                        locator=DocxLocator(body_block_index=1),
                    )
                ],
            )
        for i, element in enumerate(body, 1):
            loc = DocxLocator(body_block_index=i)
            if element.tag == W + "tbl":
                findings.append(
                    Finding(
                        code="DOCX_TABLE_STRUCTURE_UNVERIFIED",
                        severity=Severity.CRITICAL,
                        message="DOCX table requires separate row/header/exception verification",
                        locator=loc,
                    )
                )
                continue
            if element.tag != W + "p":
                continue
            if any(el.tag in {W + "del", W + "ins"} for el in element.iter()):
                findings.append(
                    Finding(
                        code="DOCX_TRACKED_CHANGES_UNVERIFIED",
                        severity=Severity.CRITICAL,
                        message="Tracked changes must be resolved by source reviewer",
                        locator=loc,
                    )
                )
                continue
            if any(el.tag in {W + "drawing", W + "object", W + "pict"} for el in element.iter()):
                findings.append(
                    Finding(
                        code="DOCX_NON_TEXT_CONTENT_UNVERIFIED",
                        severity=Severity.CRITICAL,
                        message="Embedded image or drawing may contain policy text",
                        locator=loc,
                    )
                )
            tokens: list[str] = []
            for node in element.iter():
                if node.tag == W + "t" and node.text:
                    tokens.append(node.text)
                elif node.tag in {W + "tab", W + "br", W + "cr"}:
                    tokens.append(" ")
            text = " ".join("".join(tokens).split())
            if not text:
                continue
            pstyle = element.find("./" + W + "pPr/" + W + "pStyle")
            style = pstyle.get(W + "val", "") if pstyle is not None else ""
            kind = (
                BlockKind.HEADING if style.startswith(("Heading", "Title")) else BlockKind.PARAGRAPH
            )
            blocks.append(BlockDraft(kind=kind, text=text, locator=loc))
        if not blocks:
            findings.append(
                Finding(
                    code="DOCX_TEXT_NOT_VERIFIED",
                    severity=Severity.CRITICAL,
                    message="No verifiable paragraph text; scanned document or tables may be present",
                    locator=DocxLocator(body_block_index=1),
                )
            )
        return Extraction(blocks=blocks, findings=findings)
