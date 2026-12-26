"""Independent read-only check of E000 rankings, aggregates and frozen file integrity."""

from collections import defaultdict
import hashlib
import json
from math import isclose, log2
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
SNAPSHOT = ROOT.parent / "dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1"


def unique_in_order(rows):
    result = []
    for row in rows:
        source = row["document_id"]
        if source not in result:
            result.append(source)
    return result


def verify(run):
    data = [json.loads(line) for line in (run / "rankings.jsonl").read_bytes().splitlines()]
    metrics = json.loads((run / "metrics.json").read_bytes())
    assert metrics["status"] == "COMPLETED" and len(data) == 73
    sources = defaultdict(dict)
    for line in (SNAPSHOT / "benchmark/extended/QREL_DOCUMENT_LEVEL.jsonl").read_bytes().splitlines():
        relation = json.loads(line)
        sources[relation["qid"]][relation["docid"]] = relation["relevance"]
    wanted = {
        q["question_id"] for row in (SNAPSHOT / "benchmark/extended/GOLDEN_CORE.jsonl").read_bytes().splitlines()
        if (q := json.loads(row))["frozen_split"] == "DEVELOPMENT"
    }
    assert len(wanted) == 73 and {r["qid"] for r in data} == wanted
    computed = defaultdict(lambda: defaultdict(list))
    for row in data:
        assert row["status"] == "OK" and row["qrels"] == sources[row["qid"]]
        assert len(row["chunk_top50"]) == 50 and row["chunk_top10"] == row["chunk_top50"][:10]
        grades = sources[row["qid"]]
        positives = [doc for doc, g in grades.items() if g > 0]
        all_grades = sorted(grades.values(), reverse=True)[:10]
        for track, cutoff in (("docs_from_top10_chunks", 10), ("unique_docs_from_top50_chunks", 50)):
            ranking = unique_in_order(row["chunk_top50"][:cutoff])
            actual = row["series"][track]
            assert [x["document_id"] for x in actual["documents"]] == ranking
            assert [x["judgment"] for x in actual["documents"]] == [grades.get(doc, "UNJUDGED") for doc in ranking]
            if not positives:
                assert all(v is None for v in actual["metrics"].values())
                continue
            recall = len(set(positives).intersection(ranking[:5])) / len(positives)
            hit = [i for i, d in enumerate(ranking[:10], 1) if grades.get(d, 0) == all_grades[0]]
            rr = 1 / min(hit) if hit else 0
            ideal = sum(g / log2(i + 2) for i, g in enumerate(all_grades))
            dcg = sum(grades.get(d, 0) / log2(i + 2) for i, d in enumerate(ranking[:10]))
            for key, value in (("doc_recall_at_5", recall), ("doc_mrr_best_at_10", rr),
                               ("doc_ndcg_linear_at_10", dcg / ideal)):
                assert isclose(actual["metrics"][key], value, abs_tol=1e-14)
                computed[track][key].append(value)
    for track, group in computed.items():
        for key, values in group.items():
            recorded = metrics["metrics"][track][key]
            assert recorded["denominator"] == len(values)
            assert isclose(recorded["numerator"], sum(values), abs_tol=1e-12)
            assert isclose(recorded["value"], sum(values) / len(values), abs_tol=1e-14)
    index = SNAPSHOT / "SHA256SUMS.txt"
    assert hashlib.sha256(index.read_bytes()).hexdigest() == "e5daef576fdf6946c509f9dd377004bd4e5a461a12e1272a26b0ba1df951e9c4"
    paths = set()
    for line in index.read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        path = (SNAPSHOT / name).resolve()
        assert path.is_relative_to(SNAPSHOT.resolve()) and name not in paths
        with path.open("rb") as handle:
            assert hashlib.file_digest(handle, "sha256").hexdigest() == digest
        paths.add(name)
    assert len(paths) == 250
    assert {p.relative_to(SNAPSHOT).as_posix() for p in SNAPSHOT.rglob("*") if p.is_file()} == paths | {"SHA256SUMS.txt"}
    qrel = (SNAPSHOT / "golden_evidence/QREL_FROZEN_COMPATIBILITY_OVERLAY.jsonl").read_bytes()
    assert len(qrel.splitlines()) == 195
    assert hashlib.sha256(qrel).hexdigest() == "481d222bf9988b6975e5c854b576d1069f507e4b968f44d0ec6fc905bcf374da"
    return {"verified_queries": len(data), "frozen_files": len(paths), "original_qrels": 195,
            "status": "PASS_INDEPENDENT_RANKING_AND_AGGREGATE_RECOMPUTATION"}


if __name__ == "__main__":
    assert __debug__
    print(json.dumps(verify(Path(sys.argv[1])), indent=2))
