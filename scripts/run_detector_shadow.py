"""Compare the production R3 detector with detector v2 in shadow mode (D672, ADR-004).

Run: uv run python scripts/run_detector_shadow.py dataset

Same inputs for both detectors. Nothing here reaches QA: production findings are unchanged.
Writes audit/fp_study/shadow_comparison.json and shadow_regions.csv. Labels used for scoring
are AI annotations until a person fills in the human labels.
"""

from __future__ import annotations

import collections
import csv
import json
import math
import sys
from pathlib import Path

import pdfplumber

from sarag.adapters.parsers.pdf import _unverified_tables
from sarag.adapters.parsers.pdf_hybrid import HybridPdfParserAdapter
from sarag.adapters.parsers.table_detection_v2 import DETECTOR_ID, detect_shadow
from sarag.app.corpus import load_corpus

MARGIN_DOCS = {"V21-002", "V21-004", "DOC-003"}


def _overlaps(a: object, b: object) -> bool:
    return not (a.x1 < b.x0 or a.x0 > b.x1 or a.bottom < b.top or a.top > b.bottom)  # type: ignore[attr-defined]


def _wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if not n:
        return [0.0, 0.0]
    p = k / n
    d = 1 + z * z / n
    m = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(m - h, 3), round(m + h, 3)]


def main(dataset: Path) -> int:
    corpus = load_corpus(dataset)
    study = dataset / "audit" / "fp_study"
    labels_path = study / "ai_annotations.json"
    labels = {
        a["issue_id"]: a["label"] for a in json.loads(labels_path.read_text("utf-8"))["annotations"]
    }
    rows, removed_total = [], collections.Counter()
    per_source = {}
    new_only = 0
    for entry in corpus.entries:
        if not isinstance(entry.parser, HybridPdfParserAdapter):
            continue
        path = next((dataset / "sources").glob(f"{entry.source_id}__*"))
        data = path.read_bytes()
        loose, notes = entry.parser.detector_inputs(data)
        v1_count = v2_count = kept_count = 0
        index = 0
        with pdfplumber.open(path) as pdf:
            for page_no, lines, words in loose:
                page = pdf.pages[page_no - 1]
                old = _unverified_tables(page_no, lines, words, notes)
                new = detect_shadow(
                    page_no, lines, words, notes, float(page.width), float(page.height)
                )
                removed_total.update(new.removed)
                for finding in old:
                    index += 1
                    box = finding.locator.bbox  # type: ignore[union-attr]
                    kept = any(
                        _overlaps(box, f.locator.bbox)  # type: ignore[union-attr]
                        for f in new.findings
                    )
                    kept_count += kept
                    issue = f"UTS-{entry.source_id}-{index:03d}"
                    rows.append(
                        {
                            "issue_id": issue,
                            "source_id": entry.source_id,
                            "page": page_no,
                            "v1": "FLAG",
                            "v2_shadow": "FLAG" if kept else "CLEAR",
                            "ai_label": labels.get(issue, ""),
                            "human_label": "",
                        }
                    )
                v1_count += len(old)
                v2_count += len(new.findings)
                new_only += sum(
                    not any(_overlaps(f.locator.bbox, o.locator.bbox) for o in old)  # type: ignore[union-attr]
                    for f in new.findings
                )
        if v1_count:
            per_source[entry.source_id] = {
                "v1_findings": v1_count,
                "v1_still_flagged_by_v2": kept_count,
                "v2_findings": v2_count,
            }
    sampled = [r for r in rows if r["ai_label"]]
    outcome = collections.Counter((r["ai_label"], r["v2_shadow"]) for r in sampled)
    true_total = outcome[("TRUE_TABLE", "FLAG")] + outcome[("TRUE_TABLE", "CLEAR")]
    fp_total = outcome[("FALSE_POSITIVE", "FLAG")] + outcome[("FALSE_POSITIVE", "CLEAR")]
    kept_margin = sum(r["v2_shadow"] == "FLAG" for r in rows if r["source_id"] in MARGIN_DOCS)
    report = {
        "detector": DETECTOR_ID,
        "mode": "SHADOW_NOT_PRODUCTION",
        "labels": "AI annotations, not human (D672)",
        "v1_findings": len(rows),
        # Two different counts, not a 1-to-1 mapping: how many v1 regions a v2 region still
        # overlaps, and how many regions v2 itself raises.
        "v1_still_flagged_by_v2": sum(r["v2_shadow"] == "FLAG" for r in rows),
        "v2_findings_raised": sum(s["v2_findings"] for s in per_source.values()),
        "findings_only_v2_raises": new_only,
        "margin_docs": {
            "v1": sum(r["source_id"] in MARGIN_DOCS for r in rows),
            "still_flagged": kept_margin,
        },
        "removed_inputs": dict(removed_total),
        "sample_outcome": {f"{a}/{b}": n for (a, b), n in sorted(outcome.items())},
        "true_table_recall_on_ai_labels": [
            outcome[("TRUE_TABLE", "FLAG")],
            true_total,
            _wilson(outcome[("TRUE_TABLE", "FLAG")], true_total),
        ],
        "false_positive_clear_rate_on_ai_labels": [
            outcome[("FALSE_POSITIVE", "CLEAR")],
            fp_total,
            _wilson(outcome[("FALSE_POSITIVE", "CLEAR")], fp_total),
        ],
        "true_tables_missed": [
            r["issue_id"]
            for r in sampled
            if r["ai_label"] == "TRUE_TABLE" and r["v2_shadow"] == "CLEAR"
        ],
        "per_source": per_source,
    }
    (study / "shadow_comparison.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), "utf-8"
    )
    with (study / "shadow_regions.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(report, ensure_ascii=False, indent=0))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
