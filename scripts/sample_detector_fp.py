"""Rebuild the 72-case detector sample from its seed and check it against the stored one (D672).

uv run python scripts/sample_detector_fp.py dataset                 check only, writes no file
uv run python scripts/sample_detector_fp.py dataset --output FILE   also save the report to FILE
uv run python scripts/sample_detector_fp.py dataset --write         rebuild sample72.json

Inputs and outputs live in dataset/audit/fp_study. Labels stay apart by origin: AI annotations are
in ai_annotations.json, human labels in the blind template, and neither ever feeds the sample. The
report states how many of each exist, so an AI number cannot be read as a human one.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import random
from pathlib import Path
from typing import Any

SEED = 20261104
SAMPLE_SIZE = 72


def draw(
    regions: list[dict[str, Any]], seed: int = SEED, size: int = SAMPLE_SIZE
) -> list[dict[str, Any]]:
    """Stratified by source and heuristic, proportional, at least one per stratum."""
    rng = random.Random(seed)
    strata: dict[tuple[str, str], list[dict[str, Any]]] = collections.defaultdict(list)
    for region in regions:
        strata[(region["source_id"], region["heuristic"])].append(region)
    sample: list[dict[str, Any]] = []
    for key in sorted(strata):
        items = strata[key]
        take = max(1, round(size * len(items) / len(regions)))
        sample += rng.sample(items, min(take, len(items)))
    rng.shuffle(sample)
    return sample[:size]


def _digest(rows: list[dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def main(dataset: Path, write: bool = False, output: Path | None = None) -> int:
    study = dataset / "audit" / "fp_study"
    regions = json.loads((study / "all_regions.json").read_text("utf-8"))
    rebuilt = draw(regions)
    path = study / "sample72.json"
    if write:
        path.write_text(json.dumps(rebuilt, ensure_ascii=False, indent=0), "utf-8")
    stored = json.loads(path.read_text("utf-8"))
    annotations = json.loads((study / "ai_annotations.json").read_text("utf-8"))
    template = dataset / "review" / "detector_v2_human_labels_TEMPLATE.csv"
    with template.open(encoding="utf-8-sig") as handle:
        human = sum(1 for row in csv.DictReader(handle) if row["human_label"].strip())
    report = {
        "seed": SEED,
        "size": len(rebuilt),
        "regions": len(regions),
        "regions_sha256": _digest(regions),
        "rebuilt_sha256": _digest(rebuilt),
        "stored_sha256": _digest(stored),
        "reproduced_exactly": rebuilt == stored,
        "same_issue_ids_in_same_order": [r["issue_id"] for r in rebuilt]
        == [r["issue_id"] for r in stored],
        "ai_labels": len(annotations["annotations"]),
        "ai_label_status": annotations["status"],
        "human_labels": human,
    }
    if output is not None:
        output.write_text(json.dumps(report, indent=1), "utf-8")
    print(json.dumps(report))
    return 0 if report["reproduced_exactly"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--write", action="store_true", help="rebuild sample72.json")
    parser.add_argument("--output", type=Path, help="save the report to this file")
    args = parser.parse_args()
    raise SystemExit(main(args.dataset, args.write, args.output))
