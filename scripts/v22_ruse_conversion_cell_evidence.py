"""Ruse V22A-016 reviewer-only converted-PDF cell evidence, never public citation.

This SHA-pinned conversion audit cannot establish original legacy Word OLE
cell locators. No teacher names or cell text are written: only digests, boxes,
and non-personal course codes. Keep ParserService and C1/C3 on HOLD.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import pdfplumber

from v22_ruse_doc_table_audit import (
    CODE,
    EXPECTED_CODES,
    EXPECTED_PAGES,
    SOURCE_ID,
    SOURCE_SHA256,
    TABLE_SETTINGS,
    RuseSourceHold,
    audit,
    normalize,
)


def cell_manifest(
    raw_doc: Path, converted_pdf: Path, *, expected_conversion_sha256: str
) -> dict[str, Any]:
    summary = audit(raw_doc, converted_pdf)
    if (
        len(expected_conversion_sha256) != 64
        or any(c not in "0123456789abcdef" for c in expected_conversion_sha256)
        or summary["conversion_sha256"] != expected_conversion_sha256
    ):
        raise RuseSourceHold("converted PDF SHA-256 mismatch: different rendering is unverified")
    rows: list[dict[str, Any]] = []
    with pdfplumber.open(converted_pdf) as pdf:
        for page_number, page in enumerate(pdf.pages, 1):
            tables = page.find_tables(table_settings=TABLE_SETTINGS)
            if len(tables) != 1:
                raise RuseSourceHold(f"page {page_number}: ambiguous conversion table")
            table = tables[0]
            for row_number, (texts, geometry) in enumerate(
                zip(table.extract(), table.rows, strict=True), 1
            ):
                code = normalize(texts[0])
                if not CODE.fullmatch(code):
                    continue
                if len(texts) != 6 or len(geometry.cells) != 6:
                    raise RuseSourceHold(f"{code}: wrong conversion cell count")
                cells: list[dict[str, Any]] = []
                for column, (text, bbox) in enumerate(zip(texts, geometry.cells, strict=True), 1):
                    if bbox is None or not normalize(text):
                        raise RuseSourceHold(f"{code}: missing conversion cell {column}")
                    x0, top, x1, bottom = (float(value) for value in bbox)
                    if not (0 <= x0 < x1 <= page.width and 0 <= top < bottom <= page.height):
                        raise RuseSourceHold(f"{code}: out-of-page conversion cell {column}")
                    cells.append(
                        {
                            "column": column,
                            "bbox_pdf_points": [round(v, 3) for v in (x0, top, x1, bottom)],
                            "normalized_text_sha256": hashlib.sha256(
                                normalize(text).encode("utf-8")
                            ).hexdigest(),
                        }
                    )
                rows.append(
                    {
                        "course_code": code,
                        "converted_page": page_number,
                        "converted_table": 1,
                        "converted_row": row_number,
                        "cells": cells,
                    }
                )
    if len(rows) != EXPECTED_CODES or len({r["course_code"] for r in rows}) != EXPECTED_CODES:
        raise RuseSourceHold("course cell evidence incomplete or duplicated")
    if summary["original_sha256"] != SOURCE_SHA256 or summary["converted_pages"] != EXPECTED_PAGES:
        raise RuseSourceHold("source or conversion drift")
    return {
        "schema": "v22-ruse-conversion-cell-review/1",
        "source_id": SOURCE_ID,
        "original_doc_sha256": summary["original_sha256"],
        "converted_pdf_sha256": summary["conversion_sha256"],
        "evidence_kind": "SECONDARY_CONVERTED_PDF_ONLY",
        "original_ole_cell_locator": "NOT_VERIFIED",
        "public_citation_eligible": False,
        "C1": "HOLD",
        "C2": "HOLD",
        "C3": "NOT_ADMITTED",
        "rows_with_six_cell_boxes": len(rows),
        "cells_with_text_hash_and_bbox": sum(len(row["cells"]) for row in rows),
        "cross_page_continuations": summary["cross_page_title_continuations"],
        "rows": rows,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw-doc", required=True, type=Path)
    p.add_argument("--converted-pdf", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--expected-converted-sha256", required=True)
    args = p.parse_args()
    try:
        result = cell_manifest(
            args.raw_doc,
            args.converted_pdf,
            expected_conversion_sha256=args.expected_converted_sha256,
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", "utf-8")
        print(json.dumps({key: value for key, value in result.items() if key != "rows"}))
        return 0
    except (RuseSourceHold, OSError, ValueError) as exc:
        print(json.dumps({"source_id": SOURCE_ID, "status": "HOLD", "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
