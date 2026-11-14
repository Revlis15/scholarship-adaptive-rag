"""SHA-pinned V2.2 partner PDF guard for embedded, non-policy figures.

This is non-admitting staging only. A false-positive table heuristic over a
reviewed raster illustration can be reclassified only for one exact original
RAW and exact overlay blocks; otherwise all CRITICAL findings are preserved.
The illustration text is *removed*, never quietly promoted as a table.
"""

from __future__ import annotations

import hashlib

from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.ports import BlockDraft, Extraction

from .v22_pdf_osaka_inline import normalize_osaka_inline_notes
from .v22_pdf_scanned import V22ScannedPdfHoldAdapter

OSAKA_OUICP_SHA256 = "fc2ab7bc27eca0077cd37450323c89f658336876f140ecfcb6631e4c8ff76ed3"
_OSAKA_BULLET_BOUNDS = BBox(x0=35.5, top=99.0, x1=560.5, bottom=199.0)
_OSAKA_BULLET_HASHES = frozenset(
    {
        "c1d17b73c636e6d631b09df6c90b0ca22f32ba60f559287a7c8fb919e03f1608",
        "1e015a2472adfa7e7a3b639301b088f7c2438b0e39c3f54902c307416f8b8208",
        "d23c583a1745ee5d2c8c3d193afbb12fd8280f1f237d99724b9c44e33bfdc6a3",
        "1791336485f8b10861cf8e6430b54f3642dd022b4a9a8b75d4da5639b23bbd21",
    }
)

AOTULE_2027_SHA256 = "832c549dc8d8d6103ddbc242781a40ab4e9aa6950ea15a03068a2a809cd40054"
_AOTULE_FIGURE = BBox(x0=49.22, top=504.87, x1=553.17, bottom=774.73)
_AOTULE_EXPECTED_OVERLAY = frozenset(
    {
        "Engineering schools",
        "- School of Engineering; 5 departments",
        "- School of Material and Chemical Technology; 2 departments",
        "- School of Environment and Society; 4 departments",
    }
)


def _within(inner: BBox, outer: BBox) -> bool:
    return (
        inner.x0 >= outer.x0
        and inner.x1 <= outer.x1
        and inner.top >= outer.top
        and inner.bottom <= outer.bottom
    )


class V22PartnerAnnexPdfHoldAdapter(V22ScannedPdfHoldAdapter):
    parser_id = "v22-pdf-partner-annex-figure-guard"
    parser_version = "5"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        result = super().extract(data, capture_ref=capture_ref)
        digest = hashlib.sha256(data).hexdigest()
        if digest == OSAKA_OUICP_SHA256:
            return normalize_osaka_inline_notes(
                self._review_osaka_timetable_notes(
                    self._review_osaka_short_psa_notes(self._review_osaka_bullets(result))
                )
            )
        if digest != AOTULE_2027_SHA256:
            return result

        # The original p3 figure contains a pasted school hierarchy screenshot
        # with four overlaid OCR-independent PDF text lines. Neither a canonical
        # table nor financial/eligibility claims may be inferred from the image.
        blocks_in_figure = [
            b
            for b in result.blocks
            if isinstance(b.locator, PdfLocator)
            and b.locator.page == 3
            and _within(b.locator.bbox, _AOTULE_FIGURE)
        ]
        spurious = [
            f
            for f in result.findings
            if f.code == "UNVERIFIED_TABLE_STRUCTURE"
            and isinstance(f.locator, PdfLocator)
            and f.locator.page == 3
            and _within(f.locator.bbox, _AOTULE_FIGURE)
        ]
        # Preserve the original HOLD on any source drift, geometry drift,
        # unexpected caption, extra block, or changed table detector. No
        # silence-by-heuristic: the four exact overlay lines are the proof.
        if len(spurious) != 1 or {b.text for b in blocks_in_figure} != _AOTULE_EXPECTED_OVERLAY:
            return result

        excluded_ids = {id(b) for b in blocks_in_figure}
        return Extraction(
            blocks=[b for b in result.blocks if id(b) not in excluded_ids],
            findings=[f for f in result.findings if f is not spurious[0]]
            + [
                Finding(
                    code="V22_PDF_NON_POLICY_ORG_CHART_EXCLUDED",
                    severity=Severity.INFO,
                    message=(
                        "SHA-pinned AOTULE p3 school hierarchy illustration and four "
                        "overlaid labels excluded from canonical text and table citations"
                    ),
                    locator=PdfLocator(page=3, bbox=_AOTULE_FIGURE),
                )
            ],
        )

    @staticmethod
    def _review_osaka_timetable_notes(result: Extraction) -> Extraction:
        """Original Osaka p3: bind two exact post-table CoE/term exceptions.

        PDF prints *CoE without a space and (*) as a non-numeric marker;
        neither is recognized by the shared note resolver. This correction
        is source-bound by the caller's SHA guard and by two exact table and
        note boxes. It is all-or-none: any changed text, table marker or
        geometry leaves the preexisting HOLD untouched.
        """
        expected = (
            (
                (57.14, 54.48, 538.90, 317.64),
                (36.31, 319.75, 547.06, 341.56),
                "*CoE (Certificate of Eligibility) registration can be completed",
                "Student’s CoE* registration deadline",
                "* ",
                1,
            ),
            (
                (37.60, 366.14, 559.04, 420.12),
                (36.36, 443.24, 548.16, 463.07),
                '(*) The program "Introduction to Computational Materials Design"',
                "Spring (25 Feb 2027 – 1 May 2027)(*)",
                "* ",
                4,
            ),
        )

        def near(box: BBox, coords: tuple[float, ...]) -> bool:
            return all(
                abs(x - y) <= 1.5
                for x, y in zip((box.x0, box.top, box.x1, box.bottom), coords, strict=True)
            )

        converted: dict[int, BlockDraft] = {}
        for table_box, note_box, note_start, marker_cell, replacement, cut in expected:
            tables = [
                b
                for b in result.blocks
                if b.kind is BlockKind.TABLE
                and isinstance(b.locator, PdfLocator)
                and b.locator.page == 3
                and near(b.locator.bbox, table_box)
                and b.table_context is not None
                and sum(marker_cell in (c.text or "") for c in b.table_context.cells) == 1
            ]
            notes = [
                (i, b)
                for i, b in enumerate(result.blocks)
                if b.kind is BlockKind.PARAGRAPH
                and isinstance(b.locator, PdfLocator)
                and b.locator.page == 3
                and near(b.locator.bbox, note_box)
                and b.text.startswith(note_start)
            ]
            if len(tables) != 1 or len(notes) != 1:
                return result
            idx, note = notes[0]
            if idx in converted:
                return result
            converted[idx] = note.model_copy(
                update={"kind": BlockKind.FOOTNOTE, "text": replacement + note.text[cut:]}
            )
        if len(converted) != 2:
            return result
        return Extraction(
            blocks=[converted.get(i, block) for i, block in enumerate(result.blocks)],
            findings=[
                *result.findings,
                Finding(
                    code="V22_OSAKA_SOURCE_SCOPED_TIMETABLE_NOTES_NORMALIZED",
                    severity=Severity.INFO,
                    message=(
                        "Original SHA-pinned CoE and exceptional Spring timetable notes "
                        "linked to their exact tables; still C2-only"
                    ),
                    locator=PdfLocator(
                        page=3, bbox=BBox(x0=36.31, top=54.48, x1=559.04, bottom=463.07)
                    ),
                ),
            ],
        )

    @staticmethod
    def _review_osaka_short_psa_notes(result: Extraction) -> Extraction:
        """Recognize six source-verified no-space PSA notes, never a page-wide '*' rule.

        In the original Osaka PDF, each "*Participants..." note is printed just
        BELOW its own ruled course table. The shared note_marker requires a space
        after '*', so these six lines otherwise become PARAGRAPH blocks and the
        24 credit-cell 1* references remain unresolved. This narrow adapter
        inserts only that separator and changes the six block kinds to FOOTNOTE,
        keeping their original PDF page/bbox. The unchanged source hash is already
        required by the caller. Any geometry, table count, cell count or note-text
        drift leaves ALL six notes untouched and keeps the original QA HOLD.
        """
        # physical page, table bbox, note, number of original credit-cell markers
        expected = (
            (6, (35.89, 120.76, 560.14, 474.96), "two or three", 3),
            (7, (36.61, 55.96, 559.43, 437.76), "two or three", 4),
            (8, (41.65, 93.48, 553.70, 369.72), "two or three", 3),
            (8, (36.61, 464.20, 559.42, 699.60), "two", 2),
            (9, (36.61, 80.44, 559.43, 394.08), "two or three", 3),
            (10, (36.25, 69.48, 559.67, 426.24), "two or three", 9),
        )
        starts = "*Participants have to choose "
        candidates = [
            (i, b)
            for i, b in enumerate(result.blocks)
            if isinstance(b.locator, PdfLocator) and b.text.strip().startswith(starts)
        ]
        if len(candidates) != len(expected):
            return result

        def near(box: BBox, required: tuple[float, ...]) -> bool:
            return all(
                abs(actual - wanted) <= 2.0
                for actual, wanted in zip(
                    (box.x0, box.top, box.x1, box.bottom), required, strict=True
                )
            )

        updates = {}
        for page, bbox, quantity, credits in expected:
            exact = f"{starts}{quantity} PSA courses."
            tables = [
                b
                for b in result.blocks
                if b.kind is BlockKind.TABLE
                and isinstance(b.locator, PdfLocator)
                and b.locator.page == page
                and near(b.locator.bbox, bbox)
            ]
            matched = [
                (i, b)
                for i, b in candidates
                if isinstance(b.locator, PdfLocator)
                and b.locator.page == page
                and b.text.strip() == exact
                and -4 <= b.locator.bbox.top - bbox[3] <= 25
            ]
            if len(tables) != 1 or len(matched) != 1:
                return result
            table = tables[0]
            if (
                table.table_context is None
                or sum((cell.text or "").strip() == "1*" for cell in table.table_context.cells)
                != credits
            ):
                return result
            index, note = matched[0]
            if not isinstance(note.locator, PdfLocator):
                return result
            if index in updates:
                return result
            # No other table may separate the matched original table and its note.
            if any(
                b.kind is BlockKind.TABLE
                and isinstance(b.locator, PdfLocator)
                and b.locator.page == page
                and bbox[3] < b.locator.bbox.top < note.locator.bbox.top
                for b in result.blocks
            ):
                return result
            updates[index] = note.model_copy(
                update={"kind": BlockKind.FOOTNOTE, "text": "* " + note.text.strip()[1:]}
            )
        if len(updates) != len(expected):
            return result
        return Extraction(
            blocks=[updates.get(i, b) for i, b in enumerate(result.blocks)],
            findings=[
                *result.findings,
                Finding(
                    code="V22_OSAKA_SIX_SOURCE_SCOPED_PSA_NOTES_NORMALIZED",
                    severity=Severity.INFO,
                    message=(
                        "Original-SHA and six exact table/24 credit-cell scoped "
                        "PSA note glyphs normalized; source citation/admission still gated"
                    ),
                    locator=PdfLocator(
                        page=8,
                        bbox=BBox(x0=36.61, top=93.48, x1=559.42, bottom=711.3),
                    ),
                ),
            ],
        )

    @staticmethod
    def _review_osaka_bullets(result: Extraction) -> Extraction:
        """Reclassify *only* original two aligned bullet runs, not actual tables.

        The text remains canonical paragraphs. Other tables and all unresolved
        footnote markers retain their original CRITICAL severity.
        """
        bullets = [
            b
            for b in result.blocks
            if isinstance(b.locator, PdfLocator)
            and b.locator.page == 2
            and _within(b.locator.bbox, _OSAKA_BULLET_BOUNDS)
        ]
        candidate_findings = [
            f
            for f in result.findings
            if f.code == "UNVERIFIED_TABLE_STRUCTURE"
            and isinstance(f.locator, PdfLocator)
            and f.locator.page == 2
            and _within(f.locator.bbox, _OSAKA_BULLET_BOUNDS)
        ]
        actual_hashes = {hashlib.sha256(b.text.encode("utf-8")).hexdigest() for b in bullets}
        if (
            len(bullets) != 4
            or actual_hashes != _OSAKA_BULLET_HASHES
            or len(candidate_findings) != 2
        ):
            return result
        return Extraction(
            blocks=result.blocks,
            findings=[
                f.model_copy(
                    update={
                        "code": "V22_PDF_ALIGNED_BULLET_LIST_NOT_TABLE",
                        "severity": Severity.INFO,
                        "message": (
                            "SHA-pinned Osaka p2 four original bullet paragraphs; "
                            "no row/column relation, other table and note findings unchanged"
                        ),
                    }
                )
                if any(f is target for target in candidate_findings)
                else f
                for f in result.findings
            ],
        )
