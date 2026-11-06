"""R3 (D4): table-like PDF text without a verified grid fails closed; FP/FN are measured.

The heuristic does not claim zero false negatives. The labelled set below is synthetic,
generated at test time with reportlab; rates go to r3_table_detection.json in SARAG_REPORT_DIR.
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
from typing import Any

import pytest
from reportlab import rl_config
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from conftest import ingest
from sarag.adapters.parsers.pdf import PdfParserAdapter
from sarag.app.bootstrap import Container
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.locators import PdfLocator
from sarag.domain.index.models import BuildMode, ChunkRequest

_REPORT_DIR = os.environ.get("SARAG_REPORT_DIR")
ST = getSampleStyleSheet()
CODE = "UNVERIFIED_TABLE_STRUCTURE"


def _pdf(story: list[Any]) -> bytes:
    rl_config.invariant = 1
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4).build(story)
    return buf.getvalue()


def _unruled(rows: list[list[str]], size: int = 10, pad: int | None = None) -> Table:
    style = [("FONTSIZE", (0, 0), (-1, -1), size)]
    if pad is not None:
        style += [("LEFTPADDING", (0, 0), (-1, -1), pad), ("RIGHTPADDING", (0, 0), (-1, -1), pad)]
    return Table(rows, style=TableStyle(style))


def _p(text: str, style: ParagraphStyle | None = None) -> Paragraph:
    return Paragraph(text, style or ST["Normal"])


GRID4 = [
    ["Applicant group", "Criterion", "Minimum", "Notes"],
    ["Undergraduate", "IELTS", "6.0", "(1)"],
    ["", "GPA", "3.0", ""],
    ["Master", "IELTS", "6.5", ""],
]
LONG = (
    "Applicants submit a transcript and one recommendation letter. The committee reviews each "
    "file within thirty days and may invite the applicant to an interview before the decision "
    "is published on the synthetic programme page for every cohort of the year."
)
JUSTIFIED = ParagraphStyle("justified", parent=ST["Normal"], alignment=TA_JUSTIFY)

# (label, expected_positive, story)
SAMPLES: list[tuple[str, bool, list[Any]]] = [
    ("pos_4col_with_note", True, [_unruled(GRID4), Spacer(1, 8), _p("(1) Exception: waived.")]),
    (
        "pos_3col_no_note",
        True,
        [_unruled([["Item", "Fee", "Due"], ["Form", "10", "May"], ["Exam", "20", "June"]], size=9)],
    ),
    (
        "pos_2col_key_value",
        True,
        [
            _unruled(
                [
                    ["Deadline", "30 April"],
                    ["Interview", "May"],
                    ["Result", "June"],
                    ["Start", "September"],
                ]
            )
        ],
    ),
    ("pos_tight_padding", True, [_unruled(GRID4, pad=1)]),
    (
        "pos_single_row_marker",
        True,
        [
            _unruled([["Bachelor", "GPA 3.2", "(1)"]]),
            Spacer(1, 8),
            _p("(1) Exception: partner universities exempt."),
        ],
    ),
    (
        "pos_5col_small_font",
        True,
        [
            _unruled(
                [
                    ["Group", "GPA", "IELTS", "Age", "Note"],
                    ["A", "3.0", "6.0", "30", "*"],
                    ["B", "3.2", "6.5", "35", ""],
                ],
                size=8,
            )
        ],
    ),
    ("neg_prose", False, [_p(LONG), Spacer(1, 6), _p(LONG)]),
    ("neg_justified_prose", False, [_p(LONG, JUSTIFIED), Spacer(1, 6), _p(LONG, JUSTIFIED)]),
    (
        "neg_numbered_list",
        False,
        [
            _p("1. Create an account."),
            _p("2. Upload the documents."),
            _p("3. Submit before the deadline."),
        ],
    ),
    ("neg_bullets", False, [_p("- Transcript"), _p("- Recommendation letter"), _p("- Study plan")]),
    (
        "neg_prose_footnote_ref",
        False,
        [
            _p("Interviews may be requested (1) by the panel."),
            Spacer(1, 6),
            _p("(1) Interviews are held online."),
        ],
    ),
    (
        "neg_address_block",
        False,
        [_p("Synthetic Scholarship Office"), _p("1 Example Street"), _p("Synthetic City 10000")],
    ),
    # Known hard cases kept on purpose so the report shows the heuristic's limits:
    ("pos_single_row_no_marker", True, [_unruled([["Bachelor", "GPA 3.2", "Transcript"]])]),
    (
        "neg_form_two_aligned_fields",
        False,
        [_unruled([["Name:", "____________"], ["Date:", "____________"]])],
    ),
]


def _flagged(data: bytes) -> list[dict[str, Any]]:
    extraction = PdfParserAdapter().extract(data, capture_ref="sha256:test")
    return [f.model_dump(mode="json") for f in extraction.findings if f.code == CODE]


@pytest.mark.contract("T-R3-a", "T36", "R3", "D4")
def test_unruled_table_fixture_is_held_with_reason_and_locator(container: Container) -> None:
    result = ingest(container, "r3_unruled_table")
    [finding] = [f for f in result.assessment.findings if f.code == CODE]
    assert result.assessment.status == "HOLD" and not result.indexable
    assert isinstance(finding.locator, PdfLocator) and finding.locator.page == 1
    assert "aligned columns" in finding.message
    with pytest.raises(ContractError) as exc:
        container.chunker.chunk(
            ChunkRequest(
                parser_run_id=result.run.parser_run_id,
                config_hash=container.chunker.config_hash,
                allowlisted_spans=result.document.locators,
                build_mode=BuildMode.SANDBOX_DEV,
            )
        )
    assert exc.value.code is ErrorCode.QUALITY_HOLD
    assert container.chunker._chunks == {}


@pytest.mark.contract("T-R3-b", "R3")
@pytest.mark.parametrize(
    "case", ["t06_table_ok", "t36_cross_page_note", "t36_long_table", "r3_prose_control"]
)
def test_ruled_tables_and_prose_control_are_not_flagged(container: Container, case: str) -> None:
    result = ingest(container, case)
    assert all(f.code != CODE for f in result.assessment.findings)
    assert result.indexable


@pytest.mark.contract("T-R3-c", "D4")
def test_detection_rates_on_labelled_synthetic_set_are_reported() -> None:
    rows = []
    for label, positive, story in SAMPLES:
        flagged = _flagged(_pdf(story))
        rows.append({"sample": label, "expected_positive": positive, "flagged": bool(flagged)})
    tp = sum(r["expected_positive"] and r["flagged"] for r in rows)
    fn = sum(r["expected_positive"] and not r["flagged"] for r in rows)
    fp = sum(not r["expected_positive"] and r["flagged"] for r in rows)
    tn = sum(not r["expected_positive"] and not r["flagged"] for r in rows)
    report = {
        "data": "SYNTHETIC_ONLY",
        "note": "Labelled synthetic set; not a claim about real PDFs. Zero false negatives "
        "is not claimed (D4). False positives are routed to manual review via QA HOLD.",
        "counts": {"tp": tp, "fn": fn, "fp": fp, "tn": tn},
        "false_negative_rate": round(fn / max(tp + fn, 1), 3),
        "false_positive_rate": round(fp / max(fp + tn, 1), 3),
        "samples": rows,
    }
    if _REPORT_DIR:
        folder = Path(_REPORT_DIR)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "r3_table_detection.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
    assert tp + fn + fp + tn == len(SAMPLES)
    must_detect = {"pos_4col_with_note", "pos_single_row_marker"}
    assert all(r["flagged"] for r in rows if r["sample"] in must_detect)
