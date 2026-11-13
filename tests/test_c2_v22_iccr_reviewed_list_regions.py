"""All-or-nothing source-geometry guard for reviewed ICCR section/list false positives.

No original ICCR PDF or contact details are bundled into these fixtures.
"""

from __future__ import annotations

import pytest

from sarag.adapters.parsers.v22_pdf_iccr import (
    _REVIEWED_LIST_REGIONS,
    V22IccrHraPdfHoldAdapter,
)
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.ports import BlockDraft, Extraction


def _critical_rows(sha: str) -> list[Finding]:
    return [
        Finding(
            code="UNVERIFIED_TABLE_STRUCTURE",
            severity=Severity.CRITICAL,
            message=(
                "table-like text without verified row/header/exception structure: " + reason
            ),
            locator=PdfLocator(page=page, bbox=BBox(x0=x0, top=top, x1=x1, bottom=bottom)),
        )
        for page, x0, top, x1, bottom, reason in sorted(_REVIEWED_LIST_REGIONS[sha])
    ]


@pytest.mark.parametrize(
    "sha,number",
    [
        ("d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2", 25),
        ("fbfd486643d06ce59413c156a04b764352585c6e54cb5c9ee5be60b43db4ce0a", 14),
    ],
)
def test_exact_source_list_candidates_reclassify_without_dropping_locators(
    sha: str, number: int
) -> None:
    input_rows = _critical_rows(sha)
    assert len(input_rows) == number
    result = V22IccrHraPdfHoldAdapter._review_original_list_regions(
        Extraction(blocks=[], findings=input_rows), sha
    )
    assert len(result.findings) == number
    assert all(f.severity == Severity.INFO for f in result.findings)
    assert all(f.code == "ICCR_REVIEWED_SECTION_LIST_NOT_TABLE" for f in result.findings)
    assert [f.locator for f in result.findings] == [f.locator for f in input_rows]


def test_geometry_change_missing_or_extra_region_keeps_every_critical() -> None:
    sha = "d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2"
    original = _critical_rows(sha)
    changed = list(original)
    first = changed[0]
    assert isinstance(first.locator, PdfLocator)
    changed[0] = first.model_copy(
        update={
            "locator": PdfLocator(
                page=first.locator.page,
                bbox=BBox(
                    x0=first.locator.bbox.x0,
                    top=first.locator.bbox.top + 1,
                    x1=first.locator.bbox.x1,
                    bottom=first.locator.bbox.bottom,
                ),
            )
        }
    )
    for findings in (changed, original[:-1], original + [original[0]]):
        result = V22IccrHraPdfHoldAdapter._review_original_list_regions(
            Extraction(blocks=[], findings=findings), sha
        )
        assert result.findings == findings
        assert all(f.severity == Severity.CRITICAL for f in result.findings)


def test_actual_new_ruled_table_overlap_prevents_any_reclassification() -> None:
    sha = "d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2"
    critical = _critical_rows(sha)
    first = critical[0]
    assert isinstance(first.locator, PdfLocator)
    real_table = BlockDraft(kind=BlockKind.TABLE, text="new table", locator=first.locator)
    result = V22IccrHraPdfHoldAdapter._review_original_list_regions(
        Extraction(blocks=[real_table], findings=critical), sha
    )
    assert result.findings == critical


def test_unregistered_sha_cannot_use_source_bound_review() -> None:
    sha = next(iter(_REVIEWED_LIST_REGIONS))
    original = _critical_rows(sha)
    result = V22IccrHraPdfHoldAdapter._review_original_list_regions(
        Extraction(blocks=[], findings=original), "0" * 64
    )
    assert result.findings == original
