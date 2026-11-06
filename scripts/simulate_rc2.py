"""What the Gold mapper would report with the RC2 proposal applied. Local; Gold is only read.

Run after build_gate_d_report.py: uv run python scripts/simulate_rc2.py dataset

The patched spans live in a temporary folder only. Writes audit/rc2_simulation.json. This is a
measurement for the person deciding on RC2: it approves nothing, and no mapper rule or threshold
may be tuned from its TEST cases.
"""

from __future__ import annotations

import collections
import csv
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ZIP = "gold_rc1/HUST_V21_Gold_RC1_AIdelegated.zip"
MAPPER = "gold_rc1/extracted/map_qrels_v2.py"
PRESERVED = ("FULL_SINGLE_CHUNK", "SPLIT_ACROSS_CHUNKS")


def _map(dataset: Path, spans: list[dict[str, object]], folder: Path) -> list[dict[str, str]]:
    (folder / "spans.json").write_text(json.dumps(spans, ensure_ascii=False), "utf-8")
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(dataset / MAPPER),
            "--chunks",
            str(dataset / "derived" / "preview_chunks.jsonl"),
            "--index-build-id",
            "PREVIEW-NOT-A-BUILD",
            "--spans",
            str(folder / "spans.json"),
            "--output",
            str(folder / "out"),
        ],
        check=True,
        capture_output=True,
    )
    path = folder / "out" / "01_chunk_qrels_proposed.csv"
    with path.open(encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def main(dataset: Path) -> int:
    with zipfile.ZipFile(dataset / ZIP) as package:
        qrels = json.loads(package.read("qrel_evidence_spans96.json"))
    proposal = dataset / "review" / "gold_rc2_proposal" / "patch.json"
    patches = json.loads(proposal.read_text("utf-8"))["patches"]
    by_span = {(p["case_id"], p["source_id"], p["span_no"]): p for p in patches}
    for qrel in qrels:
        for number, span in enumerate(qrel["spans"], start=1):
            patch = by_span.get((qrel["case_id"], qrel["source_id"], number))
            if patch is not None:
                if span["text"] != patch["rc1_text"]:
                    raise ValueError(f"{patch['case_id']}: proposal does not match RC1")
                span["text"] = patch["proposed_text"]
    with tempfile.TemporaryDirectory() as tmp:
        rows = _map(dataset, qrels, Path(tmp))
    statuses = collections.Counter(r["mapping_status"] for r in rows)
    patched = {(p["case_id"], p["source_id"], str(p["span_no"])) for p in patches}
    report = {
        "status": "SIMULATION_NOT_APPLIED",
        "statuses": dict(statuses),
        "preserved": sum(statuses[s] for s in PRESERVED),
        "patched_spans": [
            {
                "case_id": r["case_id"],
                "source_id": r["source_id"],
                "span_no": r["span_no"],
                "mapping_status": r["mapping_status"],
                "span_coverage": r["span_coverage"],
            }
            for r in rows
            if (r["case_id"], r["source_id"], r["span_no"]) in patched
        ],
    }
    target = dataset / "audit" / "rc2_simulation.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
