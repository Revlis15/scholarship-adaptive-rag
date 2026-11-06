"""Export source metadata from the local Source Manifest xlsx to dataset/derived (local only).

Run: uv run --no-project --with openpyxl python scripts/export_source_metadata.py dataset
Only rows with Admission status = ADMITTED are exported. The xlsx is read, never written.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import openpyxl  # type: ignore[import-untyped]

FIELDS = {
    "program_id": "Program ID",
    "title": "Source title",
    "issuer": "Issuing organization",
    "original_url": "Original URL",
    "document_type": "Document type",
    "cycle": "Applicable cycle",
    "publication_date": "Publication date",
    "effective_date": "Effective date",
    "sha256": "SHA-256",
    "admission": "Admission status",
}


def main(dataset: Path) -> int:
    book = openpyxl.load_workbook(
        dataset / "manifest" / "HUST_Corpus_V2_Source_Manifest.xlsx",
        read_only=True,
        data_only=True,
    )
    rows = book["02_DOCUMENTS"].iter_rows(values_only=True)
    header = next(rows)
    out = {}
    for row in rows:
        if not row or not row[0]:
            continue
        record = dict(zip(header, row, strict=False))
        if record["Admission status"] == "ADMITTED":
            out[record["File ID"]] = {
                key: None if record[col] is None else str(record[col])
                for key, col in FIELDS.items()
            }
    target = dataset / "derived" / "source_metadata.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True), "utf-8")
    print(f"{len(out)} admitted sources -> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
