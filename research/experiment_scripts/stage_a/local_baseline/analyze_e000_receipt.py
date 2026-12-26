"""Analyze the recorded E000 run without contacting a model or using question text."""

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

from e000_metrics import aggregate


PRIMARY = "docs_from_top10_chunks"
SECONDARY = "unique_docs_from_top50_chunks"


def analyze(run):
    summary = json.loads((run / "metrics.json").read_bytes())
    rows = [json.loads(line) for line in (run / "rankings.jsonl").read_bytes().splitlines()]
    assert summary["status"] == "COMPLETED" and summary["successful"] == len(rows) == 73
    assert len({r["qid"] for r in rows}) == len(rows)
    groups, per_query, failures = defaultdict(list), [], Counter()
    for row in rows:
        assert row["status"] == "OK" and len(row["chunk_top50"]) == 50 and len(row["chunk_top10"]) == 10
        assert row["chunk_top50"][:10] == row["chunk_top10"]
        positive = {doc for doc, grade in row["qrels"].items() if grade > 0}
        primary, secondary = row["series"][PRIMARY], row["series"][SECONDARY]
        p_docs = [item["document_id"] for item in primary["documents"]]
        s_docs = [item["document_id"] for item in secondary["documents"]]
        p_hits, s_hits = positive.intersection(p_docs[:5]), positive.intersection(s_docs[:5])
        candidate_hits = positive.intersection(s_docs)
        tags = []
        if not positive:
            tags.append("NO_POSITIVE_QREL")
        elif not candidate_hits:
            tags.append("NO_POSITIVE_IN_TOP50")
        elif not positive.intersection(p_docs):
            tags.append("POSITIVE_IN_TOP50_OUTSIDE_TOP10_CHUNKS")
        elif not p_hits:
            tags.append("POSITIVE_IN_FINAL_BUT_BEYOND_DOC_RANK5")
        elif len(p_hits) < len(positive):
            tags.append("PARTIAL_JUDGED_COVERAGE_AT5")
        if len(p_docs) < 5:
            tags.append("FINAL_UNIQUE_DEPTH_LT5")
        if len(s_hits) > len(p_hits):
            tags.append("TOP50_DOCUMENT_PROJECTION_RECOVERS_MORE_AT5")
        if primary["unjudged_documents"]:
            tags.append("FINAL_CONTAINS_UNJUDGED")
        failures.update(tags)
        entry = {
            "qid": row["qid"], "groups": "|".join(row["groups"]), "judged_positives": len(positive),
            "primary_hits_at_5": len(p_hits), "secondary_hits_at_5": len(s_hits),
            "primary_recall_at_5": primary["metrics"]["doc_recall_at_5"],
            "secondary_recall_at_5": secondary["metrics"]["doc_recall_at_5"],
            "primary_unique_depth": len(p_docs), "secondary_unique_depth": len(s_docs),
            "positive_docs_anywhere_in_top50": len(candidate_hits),
            "primary_unjudged_docs": primary["unjudged_documents"],
            "tags": "|".join(tags), "retrieval_latency_ms": row["latency_ms"]["encode_search_authorize"],
        }
        per_query.append(entry)
        for group in row["groups"]:
            groups[group].append(row)
    group_summary = {}
    for key, subset in sorted(groups.items()):
        ids = {r["qid"] for r in subset}
        cohort_tags = Counter(tag for r in per_query if r["qid"] in ids for tag in r["tags"].split("|") if tag)
        group_summary[key] = {
            "count": len(subset),
            "labels": dict(cohort_tags),
            "metrics": {track: aggregate([r["series"][track]["metrics"] for r in subset])
                        for track in (PRIMARY, SECONDARY)},
        }
    return per_query, {"groups": group_summary, "diagnostic_counts_all_dev": dict(failures)}


def main():
    run = Path(sys.argv[1])
    results, analysis = analyze(run)
    with (run / "per_query_error_analysis.csv").open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    with (run / "error_analysis.json").open("x", encoding="utf-8") as f:
        json.dump(analysis, f, indent=2)
    print(json.dumps(analysis["diagnostic_counts_all_dev"], indent=2))


if __name__ == "__main__":
    main()
