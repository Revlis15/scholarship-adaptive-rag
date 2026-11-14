"""C2 V2.2 local RAW staging smoke; never signs, indexes or prints application data.

Usage (after placing frozen files locally, never in Git):
  uv run python scripts/v22_staging_smoke.py --root dataset-v22 \
      --manifest dataset-v22/staging_inputs.json \
      --out reports/v22_staging_smoke.json

The output contains hashes, source IDs, structural locators, QA findings and preview
counts only. It contains NO extracted text, user data or indexable ChunkSet.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from sarag.app.v22_staging import load_v22_staging


def inspect(root: Path, manifest: Path) -> dict[str, Any]:
    corpus = load_v22_staging(root, manifest)
    results: list[dict[str, Any]] = []
    for entry in corpus.entries:
        result = corpus.ingest(entry)
        measured = corpus.preview(result, entry.source_id)
        chunks = [
            {
                "preview_id": item["chunk_id"],
                "text_sha256": hashlib.sha256(item["text"].encode("utf-8")).hexdigest(),
                "length": len(item["text"]),
                "part_count": len(item["parts"]),
            }
            for item in measured
        ]
        blocks = [
            {
                "kind": block.kind.value,
                "block_id": block.block_id,
                "text_sha256": hashlib.sha256(block.text.encode("utf-8")).hexdigest(),
                "locator": block.locator.model_dump(mode="json"),
            }
            for block in result.document.blocks
        ]
        results.append(
            {
                "source_id": entry.source_id,
                "source_sha256": entry.raw_sha256,
                "parser_run_id": result.run.parser_run_id,
                "parser_id": entry.parser.parser_id,
                "status": result.status.value,
                "qa_status": result.qa.status,
                "findings": [
                    {
                        "code": f.code,
                        "severity": f.severity.value,
                        "locator": (
                            f.locator.model_dump(mode="json") if f.locator is not None else None
                        ),
                    }
                    for f in result.qa.findings
                ],
                "blocks": blocks,
                "preview_only": chunks,
            }
        )
    return {
        "mode": "C2_STAGING_NON_ADMITTING_PREVIEW_ONLY",
        "admitted_source_count": 0,
        "index_created": False,
        "source_count": len(corpus.entries),
        "staging_root_sha256": corpus.root_sha256,
        "sources": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = inspect(args.root, args.manifest)
    report = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
    print(
        json.dumps(
            {
                "mode": result["mode"],
                "source_count": result["source_count"],
                "admitted_source_count": 0,
                "index_created": False,
                "source_statuses": {
                    row["source_id"]: row["qa_status"] for row in result["sources"]
                },
                "report_path": str(args.out) if args.out is not None else None,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
