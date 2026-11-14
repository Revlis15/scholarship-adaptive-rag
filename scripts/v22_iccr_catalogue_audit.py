"""Replay HLK-009 through ParserService and compare private reviewer cell geometry.

The output has coordinates and hashes only. It never authorizes publication.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from sarag.app.v22_staging import load_v22_staging
from sarag.contracts.locators import PdfLocator


def audit(root: Path, manifest: Path, reference: Path, reference_sha: str) -> dict:
    data = reference.read_bytes()
    if hashlib.sha256(data).hexdigest() != reference_sha:
        raise ValueError("reviewer geometry SHA mismatch")
    expected = json.loads(data)
    corpus = load_v22_staging(root, manifest)
    if len(corpus.entries) != 1 or corpus.entries[0].source_id != "HLK-009":
        raise ValueError("HLK-009-only manifest required")
    entry = corpus.entries[0]
    if expected["summary"]["source_sha256"] != entry.raw_sha256:
        raise ValueError("reference belongs to a different source")
    result = corpus.ingest(entry)
    reference_rows = {r["serial"]: r for r in expected["rows"]}
    geometry_failures = []
    text_differences = []
    cells = []
    blank_eligibility = []
    serials = []
    row_by_box = {}
    for block in result.document.blocks:
        table, geometry = block.table_context, block.table_geometry
        if table is None or geometry is None:
            raise ValueError("unexpected non-table block")
        slots = {(c.row_index, c.col_index): c for c in table.cells}
        for row in range(table.grid_dimensions.rows):
            if geometry.page == 1 and row == 0:
                continue
            serial = int(slots[(row, 0)].text or "")
            serials.append(serial)
            ref = reference_rows[serial]
            row_by_box[(geometry.page, round(geometry.row_edges[row], 2))] = serial
            if not slots[(row, 7)].text:
                blank_eligibility.append(serial)
            for col in range(10):
                cell = slots[(row, col)]
                bbox = geometry.cell_bbox(row, col)
                actual = [bbox.x0, bbox.top, bbox.x1, bbox.bottom]
                target = ref["cells"][col]
                geometry_ok = geometry.page == ref["physical_page"] and all(
                    abs(a - b) <= 0.02 for a, b in zip(actual, target["bbox_pt"], strict=True)
                )
                if not geometry_ok:
                    geometry_failures.append([serial, col])
                text = " ".join((cell.text or "").split())
                reference_text = " ".join(target["text"].split())
                if text != reference_text:
                    text_differences.append([serial, col])
                cells.append(
                    {
                        "serial": serial,
                        "column": col,
                        "block_id": block.block_id,
                        "locator": PdfLocator(page=geometry.page, bbox=bbox).model_dump(
                            mode="json"
                        ),
                        "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                        "reference_text_sha256": hashlib.sha256(
                            reference_text.encode()
                        ).hexdigest(),
                        "geometry_matches": geometry_ok,
                    }
                )
    border_serials = sorted(
        {
            row_by_box[(f.locator.page, round(f.locator.bbox.top, 2))]
            for f in result.qa.findings
            if f.code == "ICCR_CATALOGUE_BORDER_GLYPH_UNVERIFIED"
            and isinstance(f.locator, PdfLocator)
        }
    )
    return {
        "mode": "PRIVATE_C2_RUNTIME_AUDIT_NOT_ADMISSION",
        "source_id": entry.source_id,
        "source_sha256": entry.raw_sha256,
        "reference_sha256": reference_sha,
        "parser_id": entry.parser.parser_id,
        "parser_version": entry.parser.parser_version,
        "config_hash": entry.parser.config_hash,
        "run_id": result.run.parser_run_id,
        "qa_status": result.qa.status,
        "canonical_tables": len(result.document.blocks),
        "course_rows": len(serials),
        "course_cells": len(cells),
        "serials_complete": serials == list(range(1, 1952)),
        "geometry_mismatches": geometry_failures,
        "text_differences": text_differences,
        "border_exception_serials": border_serials,
        "blank_eligibility_serials": blank_eligibility,
        "findings": dict(Counter(f.code for f in result.qa.findings)),
        "severity_counts": dict(Counter(f.severity.value for f in result.qa.findings)),
        "admitted_source_count": 0,
        "index_created": False,
        "public_citation": "NOT_APPROVED",
        "cells": cells,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--reference-sha", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    report = audit(args.root, args.manifest, args.reference, args.reference_sha)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "cells"}))
