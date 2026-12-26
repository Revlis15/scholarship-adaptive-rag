"""Compare saved official rankings and generate aggregate and per-query research evidence."""

from collections import Counter
import csv
import json
from pathlib import Path
from statistics import mean
import sys

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parent))
from e000_metrics import METRICS, SERIES

BASE = OUT.parent / "official_e000/runs/90188da8-f189-447a-b474-7600e51858a9"


def read(path):
    return json.loads(path.read_bytes())


def rankings(path):
    return {r["qid"]: r for line in (path / "rankings.jsonl").read_bytes().splitlines() if (r := json.loads(line))}


def positive(chunks):
    return {row["document_id"] for row in chunks if type(row["judgment"]) is int and row["judgment"] > 0}


def ids(chunks):
    return [r["chunk_id"] for r in chunks]


def run():
    attempt = OUT / f"attempt-{sys.argv[1]}"
    assert read(attempt / "outcome.json")["status"] == "COMPLETE"
    bm, = (attempt / "E001L").iterdir()
    hf, = (attempt / "E002R").iterdir()
    paths = {"E001L": bm, "E002R": hf}
    dense, lexical, hybrid = [rankings(path) for path in (BASE, bm, hf)]
    assert len(dense) == 73 and dense.keys() == lexical.keys() == hybrid.keys()
    rows = []
    dense_union_gaps = Counter()
    for qid, baseline in dense.items():
        b, h = lexical[qid], hybrid[qid]
        assert baseline["qrels"] == h["qrels"] == b["qrels"]
        assert ids(baseline["chunk_top50"]) == ids(h["dense"])
        assert all(abs(a["cosine"] - z["score"]) < 1e-12 for a, z in zip(baseline["chunk_top50"], h["dense"]))
        assert b["lexical"] == h["lexical"]
        positions = Counter()
        for leg in (h["dense"], h["lexical"]):
            for i, row in enumerate(leg, 1):
                positions[row["chunk_id"]] += 1 / (60+i)
        independently_fused = sorted(positions, key=lambda cid: (-positions[cid], cid))[:50]
        assert ids(h["chunk_top50"]) == independently_fused
        assert h["chunk_top50"] == h["fused"]
        d50, d10 = positive(baseline["chunk_top50"]), positive(baseline["chunk_top10"])
        b50, b10 = positive(b["chunk_top50"]), positive(b["chunk_top10"])
        h50, h10 = positive(h["chunk_top50"]), positive(h["chunk_top10"])
        dl_docs = [{r["document_id"] for r in row["chunk_top50"]} for row in (baseline, b)]
        dense_union_gaps.update({
            "miss_top50": not d50, "only_outside_top10": bool(d50 and not d10),
            "bm25_rescues_miss_top50": bool(not d50 and b50),
            "rrf_rescues_miss_top50": bool(not d50 and h50),
            "bm25_rescues_budget_miss": bool(d50 and not d10 and b10),
            "rrf_rescues_budget_miss": bool(d50 and not d10 and h10),
            "bm25_new_final_positive_query": bool(not d10 and b10),
            "bm25_loses_final_positive_query": bool(d10 and not b10),
            "rrf_new_final_positive_query": bool(not d10 and h10),
            "rrf_loses_final_positive_query": bool(d10 and not h10),
            "lexical_only_positive_pairs": len(b50-d50), "dense_only_positive_pairs": len(d50-b50),
            "lexical_adds_positive_after_fusion_pairs": len(h50-d50),
            "dense_adds_positive_after_fusion_pairs": len(h50-b50),
            "lost_positive_after_fusion_pairs": len((d50|b50)-h50),
            "queries_lost_any_positive_after_fusion": bool((d50|b50)-h50),
        })
        rows.append({
            "qid": qid, "groups": baseline["groups"], "e000_gap": ("NO_POSITIVE_TOP50" if not d50 else
                                                                  "POSITIVE_ONLY_OUTSIDE_TOP10" if not d10 else "NONE"),
            "dense_top50_positive": sorted(d50), "bm25_top50_positive": sorted(b50), "rrf_top50_positive": sorted(h50),
            "dense_top10_positive": sorted(d10), "bm25_top10_positive": sorted(b10), "rrf_top10_positive": sorted(h10),
            "lexical_only_positives": sorted(b50-d50), "dense_only_positives": sorted(d50-b50),
            "positives_lost_in_fusion": sorted((d50|b50)-h50),
            "jaccard_dense_lexical_documents": len(dl_docs[0]&dl_docs[1])/len(dl_docs[0]|dl_docs[1]),
            "metrics": {name: {s: row["series"][s]["metrics"] for s in SERIES}
                        for name, row in (("E000", baseline), ("E001L", b), ("E002R", h))},
        })
    assert dense_union_gaps["miss_top50"] == 11 and dense_union_gaps["only_outside_top10"] == 7
    grouped = {}
    for group in sorted({g for row in rows for g in row["groups"]}):
        partition = [r for r in rows if group in r["groups"]]
        grouped[group] = {"queries": len(partition), "mean": {
            eid: {series: {key: mean(r["metrics"][eid][series][key] for r in partition) for key in METRICS}
                  for series in SERIES} for eid in ("E000", *paths)}}
    with (attempt / "per_query_error_analysis.jsonl").open("x", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True)+"\n")
    output = {
        "counts": dict(dense_union_gaps),
        "mean_dense_lexical_document_jaccard": mean(r["jaccard_dense_lexical_documents"] for r in rows),
        "grouped_means": grouped, "qid_rankings_verified": len(rows), "dense_and_sparse_leg_identity": "PASS",
        "fusion_recomputed": "PASS", "ids": {eid: path.name for eid, path in paths.items()},
    }
    (attempt / "error_analysis.json").write_text(json.dumps(output,indent=2), encoding="utf-8")
    history = []
    for eid, path in paths.items():
        run_metrics = read(path / "metrics.json")
        comparisons = read(path / "comparison.json")["paired"]
        for series_code, series in zip("AB", SERIES, strict=True):
            base_delta = comparisons["E000"][series]
            values = [run_metrics["metrics"][series][key]["value"] for key in METRICS]
            deltas = [base_delta[key]["absolute"] for key in METRICS]
            history.append([eid, "E000", series_code, "BM25" if eid == "E001L" else "Dense + BM25 RRF",
                            *(x for pair in zip(values,deltas) for x in pair),
                            *(run_metrics["latency_ms"][key] for key in ("mean","p50","p95")),
                            comparisons["E000"]["latency_ms"]["mean"]["absolute"], run_metrics["decision"], path.name])
    with (attempt / "official_registry.csv").open("x", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id","parent","series","treatment","recall","delta_recall","mrr","delta_mrr","ndcg","delta_ndcg",
                         "mean_ms","p50_ms","p95_ms","delta_mean_ms","decision","run_id"])
        writer.writerows(history)
    print(json.dumps({"counts": output["counts"], "jaccard": output["mean_dense_lexical_document_jaccard"]}))


if __name__ == "__main__":
    run()
