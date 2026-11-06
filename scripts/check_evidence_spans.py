"""Check the 109 Gold evidence spans against preview chunks (local only, Gold is read-only).

Run after corpus_gate_report.py and map_qrels_v2.py:
  uv run python scripts/check_evidence_spans.py dataset

Writes audit/gate_d_spans.csv. A span is PRESERVED only when the Gold mapper places it in one
chunk or adjacent chunks. Anything else stays open for a person to decide; the review columns
are blank on purpose.
"""

from __future__ import annotations

import collections
import csv
import difflib
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

ZIP = "gold_rc1/HUST_V21_Gold_RC1_AIdelegated.zip"
PRESERVED = {"FULL_SINGLE_CHUNK", "SPLIT_ACROSS_CHUNKS"}


def tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).casefold())


def letters(text: str) -> str:
    return "".join(tokens(text))


def _window(want: list[str], chunks: list[str]) -> int | None:
    """Fewest adjacent chunks holding every span token; None when no 12-chunk window does."""
    need = collections.Counter(want)
    bags = [collections.Counter(tokens(c)) for c in chunks]
    for size in range(1, 13):
        for start in range(0, max(len(bags) - size + 1, 0)):
            have: collections.Counter[str] = collections.Counter()
            for bag in bags[start : start + size]:
                have.update(bag)
            if not need - have:
                return size
    return None


def _verdict(status: str, token_recall: float, contiguous: float) -> str:
    """PRESERVED is the mapper's verdict. The rest stay open, labelled by what was measured."""
    if status in PRESERVED:
        return "PRESERVED"
    if contiguous >= 0.99:
        return "OPEN_TEXT_INTACT_MAPPER_LOW"  # same text in order, cut across small chunks
    if token_recall >= 0.999:
        return "OPEN_ALL_TOKENS_ORDER_DIFFERS"  # table cells or columns read in another order
    return "OPEN_TOKENS_DIFFER"  # broken words in the span, or text outside the indexed content


def main(dataset: Path) -> int:
    with zipfile.ZipFile(dataset / ZIP) as package:
        qrels = json.loads(package.read("qrel_evidence_spans96.json"))
        gold = {
            json.loads(line)["case_id"]: json.loads(line)
            for line in package.read("gold_main60_V21_RC1.jsonl").decode("utf-8").splitlines()
        }
    rows = [
        json.loads(line)
        for line in (dataset / "derived" / "preview_chunks.jsonl").read_text("utf-8").splitlines()
    ]
    by_source: dict[str, list[str]] = collections.defaultdict(list)
    status_of: dict[str, str] = {}
    for row in rows:
        by_source[row["source_id"]].append(row["text"])
        status_of[row["source_id"]] = row["qa_status"]
    mapping = {
        (m["case_id"], m["source_id"], m["span_no"]): m
        for m in csv.DictReader(
            (dataset / "audit" / "qrel_mapping_preview" / "01_chunk_qrels_proposed.csv").open(
                encoding="utf-8-sig"
            )
        )
    }
    out = []
    for qrel in qrels:
        for number, span in enumerate(qrel["spans"], start=1):
            key = (qrel["case_id"], qrel["source_id"], str(number))
            mapped = mapping.get(key, {})
            text = " ".join(by_source[qrel["source_id"]])
            want, have = tokens(span["text"]), tokens(text)
            counts = collections.Counter(have)
            recall = sum(min(v, counts[k]) for k, v in collections.Counter(want).items())
            status = mapped.get("mapping_status", "NOT_MAPPED")
            matcher = difflib.SequenceMatcher(None, letters(span["text"]), letters(text), False)
            longest = matcher.find_longest_match().size / max(len(letters(span["text"])), 1)
            out.append(
                {
                    "case_id": qrel["case_id"],
                    "source_id": qrel["source_id"],
                    "span_no": number,
                    "split": gold[qrel["case_id"]]["split"],
                    "grade": qrel["grade"],
                    "conflict_side": qrel["conflict_side"],
                    "gold_method": span.get("method"),
                    "source_qa": status_of.get(qrel["source_id"]),
                    "mapper_status": status,
                    "mapper_coverage": mapped.get("span_coverage"),
                    "tokens_in_source": round(recall / max(len(want), 1), 3),
                    "longest_contiguous_ratio": round(longest, 3),
                    "adjacent_chunks_holding_all_tokens": _window(
                        want, by_source[qrel["source_id"]]
                    ),
                    "verdict": _verdict(status, recall / max(len(want), 1), longest),
                    "reviewer_id": "",
                    "review_decision": "",
                    "reviewed_at": "",
                }
            )
    target = dataset / "audit" / "gate_d_spans.csv"
    with target.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(out[0]))
        writer.writeheader()
        writer.writerows(out)
    print("spans", len(out), collections.Counter(r["verdict"] for r in out))
    print("mapper", collections.Counter(r["mapper_status"] for r in out))
    print("by source QA", collections.Counter((r["source_qa"], r["verdict"]) for r in out))
    for r in out:
        if r["verdict"] != "PRESERVED":
            print(
                r["verdict"],
                r["case_id"],
                r["source_id"],
                r["split"],
                r["source_qa"],
                r["mapper_status"],
                r["mapper_coverage"],
                "tok",
                r["tokens_in_source"],
                "contig",
                r["longest_contiguous_ratio"],
                r["gold_method"],
            )
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
