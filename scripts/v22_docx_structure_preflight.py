"""Local V2.2 DOCX OOXML structural QA, no applicant text, no corpus admission.

Standard-library-only. Counts original tables, cells, merges, tracked changes,
content controls, media and external relationships. Does not export text,
full URLs, images, author names or personal fields; no flattening or citations.

Usage:
    python scripts/v22_docx_structure_preflight.py --root /private/raw --out /private/docx.json
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_DOC_BYTES = 25_000_000
MAX_XML_BYTES = 10_000_000


def inspect_file(path: Path) -> dict[str, object]:
    raw = path.read_bytes()
    source_id = path.name.split("__", 1)[0]
    result: dict[str, object] = {
        "source_id": source_id,
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
        "raw_bytes": len(raw),
        "C1": "UNCHANGED_OWNER_GATE",
        "C2": "STRUCTURE_PREFLIGHT_NOT_PARSER_PASS",
        "C3": "NOT_ADMITTED",
    }
    if len(raw) > MAX_DOC_BYTES:
        raise ValueError("DOCX exceeds bounded probe size")
    with ZipFile(io.BytesIO(raw)) as zf:
        file_info = zf.getinfo("word/document.xml")
        if file_info.file_size > MAX_XML_BYTES:
            raise ValueError("OOXML document.xml exceeds bounded probe size")
        document = ET.fromstring(zf.read(file_info))
        body = document.find(".//" + W + "body")
        if body is None:
            raise ValueError("OOXML word/document.xml has no body")
        blocks = list(body)
        paths = zf.namelist()
        external_relations = 0
        if "word/_rels/document.xml.rels" in paths:
            rel = ET.fromstring(zf.read("word/_rels/document.xml.rels"))
            external_relations = sum(
                node.attrib.get("TargetMode") == "External" for node in rel
            )
        result.update(
            {
                "direct_body_blocks": len(blocks),
                "direct_paragraphs": sum(node.tag == W + "p" for node in blocks),
                "direct_tables": sum(node.tag == W + "tbl" for node in blocks),
                "all_tables": len(document.findall(".//" + W + "tbl")),
                "table_rows": len(document.findall(".//" + W + "tr")),
                "table_cells": len(document.findall(".//" + W + "tc")),
                "merge_vertical": len(document.findall(".//" + W + "vMerge")),
                "merge_horizontal": len(document.findall(".//" + W + "gridSpan")),
                "tracked_inserts": len(document.findall(".//" + W + "ins")),
                "tracked_deletes": len(document.findall(".//" + W + "del")),
                "content_controls": len(document.findall(".//" + W + "sdt")),
                "drawing_objects": len(document.findall(".//" + W + "drawing")),
                "media_parts": sum(p.startswith("word/media/") for p in paths),
                "external_relations": external_relations,
                "macro_parts": sum(p.endswith("vbaProject.bin") for p in paths),
            }
        )
    result["table_gate"] = (
        "HOLD_ROW_CELL_PROVENANCE" if result["all_tables"] else "PARAGRAPH_QA_PENDING"
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    paths = sorted(args.root.glob("*__*.docx"))
    paths += sorted(args.root.glob("V22G-055__*.zip"))
    results = []
    for path in paths:
        try:
            results.append(inspect_file(path))
        except (OSError, ValueError, ET.ParseError, KeyError) as exc:
            results.append(
                {
                    "source_id": path.name.split("__", 1)[0],
                    "hold_reason": type(exc).__name__,
                    "C2": "HOLD_RAW_STRUCTURE_UNREADABLE",
                    "C3": "NOT_ADMITTED",
                }
            )
    aggregate = Counter(
        "table_present" if entry.get("all_tables", 0) else "no_table_or_error"
        for entry in results
    )
    payload = {
        "schema": "v22_docx_preflight/1",
        "gate": "STRUCTURE_ONLY_C1_HOLD_C2_REAL_QA_NOT_DONE_C3_NOT_ADMITTED",
        "summary": dict(aggregate),
        "sources": results,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf8",
    )
    print(f"Inspected OOXML files: {len(results)}; output: {args.out}")


if __name__ == "__main__":
    main()
