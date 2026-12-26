"""Consolidate official Batch B2 evaluations (evidence/b2_official/eval/*.json) into one JSON + markdown tables.
Descriptive only: no winner is selected (B3/B4 pending). usage: python b2_report.py"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
EV = HERE / "evidence" / "b2_official"
ORDER = ("E011S", "E011O", "E001", "E001L", "E002R", "E003D")
EXEC = {"E011S": "5wcvp", "E011O": "7btnk", "E001": "8mf57", "E001L": "zgwpm", "E002R": "m9v5z", "E003D": "offline replay (local)"}
S = ("docs_from_top10_chunks", "unique_docs_from_top50_chunks")
M = ("doc_recall_at_5", "doc_mrr_best_at_10", "doc_ndcg_linear_at_10")


def restore(eid, which):
    p = EV / "runs" / f"{eid}_restore_{which}" / "exp_restore.json"
    if not p.exists():
        return None
    r = json.loads(p.read_text("utf-8"))
    return {k: r.get(k) for k in ("status", "checkpoint_ledger_only", "live_policy", "serving_open", "identity_matches")}


def main():
    out, md = {"schema": "sl26-b2-official-report-v1", "experiments": {}}, []
    base = None
    for eid in ORDER:
        j = json.loads((EV / "eval" / f"{eid}.json").read_text("utf-8"))
        sc = j["science"]
        base = base or sc["e000_gcp_metrics"]
        failed = [k for k, v in j["integrity"]["checks"].items() if not v]
        row = {"execution": EXEC[eid], "integrity_failed_checks": failed, "replication": j["replication"]["status"],
               "replication_checks": j["replication"]["checks"],
               "metrics": {s: {m: sc["metrics"][s][m]["value"] for m in M} for s in S},
               "delta_vs_e000_gcp": sc["delta_vs_e000_gcp"], "paired_vs_e000_gcp": sc["paired_vs_e000_gcp"],
               "aggregate_delta_vs_local": j["replication"]["aggregate_deltas_vs_local"],
               "candidate_coverage_top50_macro": sc["candidate_coverage_top50_macro"],
               "unique_depth_mean": {s: sc["unique_depth"][s]["treatment"]["mean"] for s in S}, "shares": sc["shares"]["treatment"],
               "runtime": j.get("runtime"), "restore": {"test_ledger": restore(eid, "test"), "live_ledger": restore(eid, "live")},
               "evaluator_sha256": j["evaluator_sha256"]}
        if "vectors" in j["replication"]:
            row["vectors_v2"] = j["replication"]["vectors"]
        if "dense_v2" in j["replication"]:
            row["dense_top10_exact"] = j["replication"]["dense_v2"]["top10_exact_order_queries"]
        out["experiments"][eid] = row
    out["e000_gcp_metrics"] = {s: {m: base[s][m]["value"] for m in M} for s in S}
    (EV / "B2_OFFICIAL_RESULTS.json").write_text(json.dumps(out, indent=1, sort_keys=True), "utf-8")
    f = lambda x: f"{x:.4f}"  # noqa: E731
    for s in S:
        md.append(f"\n### Series {'A' if s == S[0] else 'B'} ({s})\n")
        md.append("| Exp | R@5 | MRR@10 | nDCG@10 | ΔR@5 [95% CI] | ΔMRR [95% CI] | ΔnDCG [95% CI] | +/−/= (nDCG) |")
        md.append("|---|---|---|---|---|---|---|---|")
        b = out["e000_gcp_metrics"][s]
        md.append(f"| E000@GCP | {f(b[M[0]])} | {f(b[M[1]])} | {f(b[M[2]])} | — | — | — | — |")
        for eid, r in out["experiments"].items():
            p = r["paired_vs_e000_gcp"][s]
            cells = [f"{p[m]['absolute']:+.4f} [{p[m]['paired_bootstrap_95'][0]:+.4f}, {p[m]['paired_bootstrap_95'][1]:+.4f}]" for m in M]
            n = p[M[2]]
            md.append(f"| {eid} | {f(r['metrics'][s][M[0]])} | {f(r['metrics'][s][M[1]])} | {f(r['metrics'][s][M[2]])} | "
                      + " | ".join(cells) + f" | {n['improved']}/{n['declined']}/{n['unchanged']} |")
    md.append("\n### Coverage, depth, duplicates, runtime\n")
    md.append("| Exp | Cov@50 | Depth A | Dup A | Unjudged A | Chunks | Trunc | Lat mean/p50/p95 ms | Build s | Max |Δ| vs local |")
    md.append("|---|---|---|---|---|---|---|---|---|---|")
    for eid, r in out["experiments"].items():
        rt = r["runtime"] or {}
        lat = rt.get("latency_ms_encode_search_authorize")
        mx = max(abs(v) for s_ in r["aggregate_delta_vs_local"].values() for v in s_.values())
        md.append(f"| {eid} | {f(r['candidate_coverage_top50_macro']['treatment'])} | {r['unique_depth_mean'][S[0]]:.2f} | "
                  f"{f(r['shares'][S[0]]['duplicate_share'])} | {f(r['shares'][S[0]]['unjudged_chunk_share'])} | {rt.get('chunks', '—')} | "
                  f"{rt.get('truncated_chunks', '—')} | " + (f"{lat['mean']:.1f}/{lat['p50']:.1f}/{lat['p95']:.1f}" if lat else "—") + " | "
                  + (f"{rt['index_build_timing_s'].get('total_elapsed_seconds', 0):.1f}" if rt.get("index_build_timing_s") else "—")
                  + f" | {mx:.2e} |")
    (EV / "B2_OFFICIAL_TABLES.md").write_text("\n".join(md) + "\n", "utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
