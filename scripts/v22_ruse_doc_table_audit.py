"""Local, SHA-pinned Ruse V22A-016 legacy OLE Word DOC table QA.

AUDIT ONLY: an ephemeral LibreOffice conversion, not original-DOC typed
provenance, production ParserService, C1 owner approval, or C3 admission.
Fail closed if original bytes, table geometry or any row relation drifts.
Do not export staff names or applicant records.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pdfplumber

SOURCE_ID = "V22A-016"
SOURCE_SHA256 = "275cd5582cdff4d132fea27a434cee04ff3a53fd71aa1f4b6821027f7907cdfa"
OLE_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")
EXPECTED_CODES = 134
EXPECTED_FIRST_NO = 2
EXPECTED_SECOND_NO = 10
EXPECTED_PAGES = 5
CODE = re.compile(r"(?:S|SB|SM)\d{4,6}\Z")
VERTICAL_LINES = [44.0, 100.7, 228.3, 277.9, 469.3, 511.8, 554.3]
TABLE_SETTINGS: dict[str, Any] = {
    "vertical_strategy": "explicit",
    "explicit_vertical_lines": VERTICAL_LINES,
    "horizontal_strategy": "lines",
    "snap_tolerance": 2,
    "intersection_tolerance": 4,
}


class RuseSourceHold(ValueError):
    """Original source/converted table changed; do not promote its claims."""


def normalize(text: str | None) -> str:
    return " ".join((text or "").split())


def extract_rows(
    pages: Sequence[Sequence[Sequence[Sequence[str | None]]]],
) -> list[dict[str, Any]]:
    """Extract the source-pinned six-column grid, retaining page-break locators."""
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for page_idx, tables in enumerate(pages, 1):
        if len(tables) != 1:
            raise RuseSourceHold(f"page {page_idx}: expected one table, got {len(tables)}")
        for row_idx, original in enumerate(tables[0], 1):
            if len(original) != 6:
                raise RuseSourceHold(f"page {page_idx} row {row_idx}: expected exactly 6 columns")
            row = [normalize(x) for x in original]
            key = row[0]
            if CODE.fullmatch(key):
                if key in seen:
                    raise RuseSourceHold(f"duplicate course ID {key}")
                seen.add(key)
                if not row[1] or not row[2].isdigit() or not (1 <= int(row[2]) <= 30):
                    raise RuseSourceHold(f"course {key}: empty title or invalid ECTS")
                if row[4] not in {"YES", "NO"} or row[5] not in {"YES", "NO"}:
                    raise RuseSourceHold(f"course {key}: semester fields not intact")
                if row[4] == row[5] == "NO":
                    raise RuseSourceHold(f"course {key}: both semesters NO")
                result.append(
                    {
                        "code": key,
                        "title": row[1],
                        "ects": int(row[2]),
                        "semester_1": row[4],
                        "semester_2": row[5],
                        "conversion_locator": [{"page": page_idx, "table": 1, "row": row_idx}],
                    }
                )
                continue
            if (
                page_idx in {2, 3}
                and row_idx == 1
                and not row[0]
                and bool(row[1])
                and not any(row[2:])
                and result
                and result[-1]["conversion_locator"][-1]["page"] == page_idx - 1
            ):
                if (page_idx, row[1]) not in {(2, "Engineering"), (3, "Security")}:
                    raise RuseSourceHold("unexpected cross-page title continuation")
                result[-1]["title"] += " " + row[1]
                result[-1]["conversion_locator"].append(
                    {"page": page_idx, "table": 1, "row": row_idx}
                )
                continue
            if not any(row):
                continue
            if (
                (page_idx == 1 and row_idx in {1, 2, 3})
                or (page_idx == 4 and row_idx == 14 and "ADDITIO" in " ".join(row))
                or (page_idx == 5 and row_idx == 1 and "MAS" in " ".join(row))
            ):
                continue  # inspected headers, not independent programme claims
            raise RuseSourceHold(f"unverified non-course row page {page_idx} row {row_idx}")
    if len(result) != EXPECTED_CODES:
        raise RuseSourceHold(f"expected {EXPECTED_CODES} rows, got {len(result)}")
    if sum(x["semester_1"] == "NO" for x in result) != EXPECTED_FIRST_NO:
        raise RuseSourceHold("first-semester NO count changed")
    if sum(x["semester_2"] == "NO" for x in result) != EXPECTED_SECOND_NO:
        raise RuseSourceHold("second-semester NO count changed")
    return result


def audit(doc_path: Path, converted_pdf: Path) -> dict[str, Any]:
    original = doc_path.read_bytes()
    sha = hashlib.sha256(original).hexdigest()
    if sha != SOURCE_SHA256 or not original.startswith(OLE_SIGNATURE):
        raise RuseSourceHold("V22A-016 original OLE signature or SHA-256 mismatch")
    with pdfplumber.open(converted_pdf) as converted:
        if len(converted.pages) != EXPECTED_PAGES:
            raise RuseSourceHold("expected five controlled conversion pages")
        if any(
            abs(page.width - 595.304) > 2 or abs(page.height - 841.890) > 2
            for page in converted.pages
        ):
            raise RuseSourceHold("conversion page dimensions changed")
        pages = [p.extract_tables(table_settings=TABLE_SETTINGS) for p in converted.pages]
    rows = extract_rows(pages)
    ordered = sorted(rows, key=lambda x: x["code"])
    compact = "\n".join(
        f"{x['code']}|{x['ects']}|{x['semester_1']}|{x['semester_2']}" for x in ordered
    )
    titles = "\n".join(
        f"{x['code']}|{x['title']}|{x['ects']}|{x['semester_1']}|{x['semester_2']}" for x in ordered
    )
    return {
        "source_id": SOURCE_ID,
        "original_sha256": sha,
        "conversion_sha256": hashlib.sha256(converted_pdf.read_bytes()).hexdigest(),
        "converted_pages": EXPECTED_PAGES,
        "course_rows": len(rows),
        "unique_course_ids": len({x["code"] for x in rows}),
        "first_semester_yes": sum(x["semester_1"] == "YES" for x in rows),
        "second_semester_yes": sum(x["semester_2"] == "YES" for x in rows),
        "sum_ects": sum(x["ects"] for x in rows),
        "cross_page_title_continuations": [
            {"code": x["code"], "conversion_locators": x["conversion_locator"]}
            for x in rows
            if len(x["conversion_locator"]) > 1
        ],
        "code_ects_semester_sha256": hashlib.sha256(compact.encode()).hexdigest(),
        "code_title_ects_semester_sha256": hashlib.sha256(titles.encode()).hexdigest(),
        "semantic_qa": "SOURCE_BOUND_CONVERSION_TABLE_134_OF_134",
        "original_doc_typed_locator": "NOT_IMPLEMENTED",
        "app_parser_service_QA": "NOT_RUN",
        "C1_publication_approval": "HOLD",
        "C3_admission": "NOT_ADMITTED",
    }


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw-doc", required=True, type=Path)
    cli.add_argument("--converted-pdf", type=Path)
    cli.add_argument("--summary-out", type=Path)
    args = cli.parse_args()
    try:
        if args.converted_pdf:
            info = audit(args.raw_doc, args.converted_pdf)
        else:
            if not shutil.which("libreoffice"):
                raise RuseSourceHold("LibreOffice missing: source layout cannot be checked")
            with tempfile.TemporaryDirectory(prefix="ruse_qa_") as temporary:
                user_profile = (Path(temporary) / "lo_profile").as_uri()
                p = subprocess.run(
                    [
                        "libreoffice",
                        f"-env:UserInstallation={user_profile}",
                        "--headless",
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        temporary,
                        str(args.raw_doc.resolve()),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=90,
                    check=False,
                )
                pdf = Path(temporary) / (args.raw_doc.stem + ".pdf")
                if p.returncode != 0 or not pdf.is_file():
                    raise RuseSourceHold("LibreOffice controlled conversion failed")
                info = audit(args.raw_doc, pdf)
        if args.summary_out:
            args.summary_out.parent.mkdir(parents=True, exist_ok=True)
            args.summary_out.write_text(json.dumps(info, indent=2) + "\n", "utf8")
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    except (OSError, RuseSourceHold, subprocess.TimeoutExpired) as exc:
        print(json.dumps({"source_id": SOURCE_ID, "status": "HOLD", "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
