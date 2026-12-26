"""SL26-RP1-BR2-DEPTH-REPLAY-V1: B-R2 candidate-depth OFFLINE REPLAY from the B-R1 (E041R-RP1) raw output.

No model inference. For depth k in {10, 20, 30} the treatment list is rebuilt from the B-R1 scores of the same execution:
the first k dense candidates ordered by (-rerank_score, dense_rank) (the frozen deterministic tie policy), followed by dense
candidates k+1..50 in dense order (so Series B keeps the same 50 chunks). R50 = the B-R1 treatment unchanged.
Assumption (replay-only): the score of a pair does not depend on the other pairs scored. Batches are formed in dense order
(batch 4), so for k = 20 every batch is identical to B-R1; for k = 10 and 30 only the final partial batch differs in padding
(masked; possible float-level differences). Actual latency is NOT inferred here.

Integrity first (evaluate_research_rp1.gate: upload receipt digests, projection/membership pins, receipt, V5 check_rankings);
the QREL is loaded only after a complete gate. Science = evaluate_e041r_v5 (per_query, compare = wave1.paired 10 000 / 1103,
classify, subsets). Dev only.
Usage: replay_br2_depth.py --run <B-R1 main evidence dir> --workload <depth_workload.json> --out <new dir>
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate_research_rp1 as RP1E  # noqa: E402  (sets sys.path for V5)

V5 = RP1E.V5
VERSION = "SL26-RP1-BR2-DEPTH-REPLAY-V1"
DEPTHS = (10, 20, 30, 50)
MS_PER_TOKEN_NOTE = "projection only: padded tokens x B-R1 forward throughput; actual latency requires GCP measurement"


def depth_rows(rows: dict, k: int) -> dict:
    out = {}
    for q, r in rows.items():
        t = r["rerank"]["chunk_top50"]
        head = sorted((x for x in t if x["dense_rank"] <= k), key=lambda x: (-x["rerank_score"], x["dense_rank"]))
        tail = sorted((x for x in t if x["dense_rank"] > k), key=lambda x: x["dense_rank"])
        nr = copy.deepcopy(r)
        nr["rerank"]["chunk_top50"] = head + tail
        nr["rerank"]["chunk_top10"] = (head + tail)[:10]
        out[q] = nr
    return out


def as_control(rows: dict) -> dict:
    """Rows whose 'control' (chunk_top50) is the R50 treatment, for R_k vs R50 comparisons."""
    out = {}
    for q, r in rows.items():
        nr = copy.deepcopy(r)
        nr["chunk_top50"] = [{"chunk_id": x["chunk_id"], "document_id": x["document_id"]} for x in r["rerank"]["chunk_top50"]]
        out[q] = nr
    return out


def ndcg(per, branch, q):
    return per[q][branch]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"]


def group(per, qids):
    d = [ndcg(per, "treatment", q) - ndcg(per, "control", q) for q in qids]
    return {"n": len(qids), "mean_delta_ndcg10": sum(d) / len(d) if d else None, "improved": sum(x > 1e-14 for x in d),
            "declined": sum(x < -1e-14 for x in d), "unchanged": sum(abs(x) <= 1e-14 for x in d)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--workload", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    rows, receipt, qids, _ = RP1E.gate(a.run)  # raises V5.IntegrityFailure before any QREL access
    import evaluate_exp_gcp as G
    grades = G.qrels()[0]
    work = json.loads(a.workload.read_bytes())
    assert work["totals"]["50"]["padded"] == receipt["padded_tokens"]
    tps = receipt["padded_tokens_per_forward_second"]
    e004m, e004q = V5.historical(*V5.E004M_RANKINGS), V5.historical(*V5.E004Q_RANKINGS)
    sets = V5.subsets(e004m, e004q, grades)
    base = {q: {"control": V5.evaluate(V5.docs(rows[q]["chunk_top50"]), grades[q])} for q in qids}
    perfect = sorted(q for q in qids if base[q]["control"]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"] >= 1 - 1e-12)
    r50 = depth_rows(rows, 50)
    rep = {"version": VERSION, "kind": "OFFLINE_REPLAY (not a GCP execution)", "source_execution": "sl-research-rp-296ck",
           "dev_only": True, "primary": list(V5.PRIMARY), "depths": {}}
    for k in DEPTHS:
        rk = depth_rows(rows, k)
        per = V5.per_query(rk, grades, qids)
        vs_dense = V5.compare(per, 73)
        per50 = V5.per_query({q: {**as_control(r50)[q], "rerank": rk[q]["rerank"]} for q in qids}, grades, qids) if k != 50 else None
        vs_r50 = V5.compare(per50, 73) if per50 else None
        cov = []
        for q in qids:
            pos = {d for d, g in grades[q].items() if g > 0}
            if pos:
                cov.append(len(pos & set(V5.docs(rows[q]["chunk_top50"][:k]))) / len(pos))
        padded = work["totals"][str(k)]["padded"]
        rep["depths"][f"R{k}"] = {
            "vs_dense_control": vs_dense, "vs_R50": vs_r50,
            "candidate_coverage_at_k": {"mean": sum(cov) / len(cov), "n": len(cov)},
            "groups_vs_dense": {"ranking_failure_11": group(per, sets["ranking_failure_11"]),
                                "stage_a_15": group(per, sets["stage_a_15"]),
                                "dense_perfect": group(per, perfect)},
            "rerank_workload": {**work["totals"][str(k)], "share_of_R50": padded / work["totals"]["50"]["padded"],
                                "projected_forward_s_per_query": padded / tps / 73, "projection_note": MS_PER_TOKEN_NOTE},
            "per_query_ndcg10": {q: ndcg(per, "treatment", q) for q in sorted(qids)}}
    rep["dense_control_ndcg10"] = {q: base[q]["control"]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"]
                                   for q in sorted(qids)}
    rep["measured_b_r1"] = {"treatment_latency_mean_ms": receipt["latency_total_ms"]["treatment"]["mean"],
                            "control_latency_mean_ms": receipt["latency_total_ms"]["control"]["mean"],
                            "forward_tokens_per_s": tps}
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "br2_depth_replay.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str), "utf-8")
    P = V5.PRIMARY
    for k, d in rep["depths"].items():
        x = d["vs_dense_control"][P[0]]
        print(k, {m: (round(x[m]["treatment"], 4), round(x[m]["absolute"], 4), [round(v, 4) for v in x[m]["paired_bootstrap_95"]],
                      x[m]["improved"], x[m]["declined"], x[m]["unchanged"], x[m]["classification"]) for m in V5.METRICS})
        if d["vs_R50"]:
            y = d["vs_R50"][P[0]][P[1]]
            print("   vs R50 ndcg", round(y["absolute"], 4), [round(v, 4) for v in y["paired_bootstrap_95"]],
                  y["improved"], y["declined"], y["unchanged"])
        print("   cov@k", round(d["candidate_coverage_at_k"]["mean"], 4), "groups", json.dumps(d["groups_vs_dense"]),
              "proj s/q", round(d["rerank_workload"]["projected_forward_s_per_query"], 2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
