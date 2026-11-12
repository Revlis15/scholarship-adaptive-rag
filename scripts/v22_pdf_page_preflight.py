"""Optional local RAW-page metadata preflight, never a C1/C2/C3 PASS.

Requires PyMuPDF in the operator QA environment (not a web app dependency).
Exports source IDs, original hashes, and page geometry counts only, never
PDF text, OCR, applicant records or page images.

Usage:
    python scripts/v22_pdf_page_preflight.py --root /private/v22_raw --out /private/b26.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import fitz  # type: ignore[import-untyped]


def inspect_file(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    pages: list[dict[str, Any]] = []
    with fitz.open(stream=data, filetype="pdf") as document:
        for page in document:
            text_chars = sum(not char.isspace() for char in page.get_text("text"))
            images = page.get_image_info(xrefs=False)
            image_areas: list[float] = []
            for image in images:
                x0, y0, x1, y1 = image["bbox"]
                image_areas.append(max(0, x1 - x0) * max(0, y1 - y0))
            area = page.rect.get_area()
            max_area = max(image_areas, default=0.0) / area if area else 0.0
            if text_chars == 0 and images:
                category = "IMAGE_ONLY_NO_TEXT"
            elif text_chars == 0:
                category = "NO_TEXT_NO_IMAGE_REVIEW"
            elif sum(image_areas) / area >= 0.25 if area else False:
                category = "TEXT_AND_LARGE_IMAGE"
            else:
                category = "TEXT_LAYER"
            paths = (
                len(page.get_drawings())
                if category == "NO_TEXT_NO_IMAGE_REVIEW"
                else None
            )
            pages.append(
                {
                    "page": page.number + 1,
                    "characters_nonspace": text_chars,
                    "raster_objects": len(images),
                    "largest_image_page_fraction": round(min(max_area, 1.0), 3),
                    "vector_paths_without_text": paths,
                    "category": category,
                }
            )
    return {
        "source_id": path.name.split("__", 1)[0],
        "original_sha256": hashlib.sha256(data).hexdigest(),
        "byte_length": len(data),
        "physical_pages": len(pages),
        "page_types": dict(Counter(p["category"] for p in pages)),
        "pages": pages,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    sources = []
    for path in sorted(args.root.glob("*__*.pdf")):
        source_id = path.name.split("__", 1)[0]
        if not source_id.startswith(("V22", "HLK-", "HUC-")):
            continue
        try:
            sources.append(inspect_file(path))
        except Exception as exc:
            sources.append(
                {
                    "source_id": source_id,
                    "probe_failed": type(exc).__name__,
                    "qa": "HOLD_PDF_UNREADABLE",
                }
            )
    output = {
        "schema": "v22_pdf_page_preflight/1",
        "gate": "METADATA_ONLY_NOT_PARSERSERVICE_PASS_NOT_C1_NOT_C3",
        "sources": sources,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(f"Source files checked: {len(sources)}; file: {args.out}")


if __name__ == "__main__":
    main()
