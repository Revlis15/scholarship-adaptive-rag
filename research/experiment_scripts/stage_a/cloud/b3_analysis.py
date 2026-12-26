"""B3 descriptive comparison E000@GCP vs E004M@GCP vs E004Q@GCP (Dev only). Reuses the frozen SL26-GEN-EVAL-V1 scoring
(read-only import; no evaluator change). Adds: E004M vs E004Q paired bootstrap, per-query gains/losses, complementarity
(oracle best-of upper bounds), and a descriptive escalation analysis (E5-small -> BGE-M3/Qwen) using only E000 top-1 cosine as
a hypothetical signal. No router is built; nothing here is a model choice.
usage (from phase11_research_initialization, PYTHONPATH=<source>/src): python gcp_stage_a_20261209/scripts/b3_analysis.py"""

import hashlib
import json
import sys
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate_exp_gcp as G  # noqa: E402  frozen V1 (checksum asserted below)

STAGE = HERE.parent
EV = STAGE / "evidence" / "b2_official"
assert hashlib.sha256((HERE / "evaluate_exp_gcp.py").read_bytes()).hexdigest() == "13ffe0aaa3276dd6747951c347927ef29f952c40def67e42c64d5f86a20b0f0f"
RUNS = {"E000": STAGE / "evidence/e000_official/gcp_evidence", "E004M": EV / "runs/E004M", "E004Q": EV / "runs/E004Q"}
RUNS = {k: v for k, v in RUNS.items() if (v / "rankings.jsonl").exists()}
q, _ = G.qrels()
rows = {k: G.read_rows(v / "rankings.jsonl", gcp=True) for k, v in RUNS.items()}
order = list(rows["E000"])
per = {k: G.score_rows(r, q)[0] for k, r in rows.items()}
S, M = G.SERIES, G.METRICS


def vec(e, s, m):
    return [per[e][k][s]["metrics"][m] for k in order]


out = {"schema": "sl26-b3-analysis-v1", "dev_only": True, "queries": len(order), "models": list(RUNS),
       "rankings_sha256": {k: G.sha_file(v / "rankings.jsonl") for k, v in RUNS.items()}, "pairs": {}, "complementarity": {}}
models = list(RUNS)
for i, a in enumerate(models):
    for b in models[i + 1:]:
        out["pairs"][f"{b}_vs_{a}"] = {s: {m: G.paired(vec(b, s, m), vec(a, s, m)) for m in M} for s in S}
for s in S:
    c = {}
    for m in M:
        v = {e: vec(e, s, m) for e in models}
        c[m] = {"mean": {e: mean(v[e]) for e in models}}
        if len(models) > 1:
            c[m]["oracle_best_of_all"] = mean(max(x) for x in zip(*v.values()))
            for e in models[1:]:
                c[m][f"oracle_E000_or_{e}"] = mean(max(x, y) for x, y in zip(v["E000"], v[e]))
        if {"E004M", "E004Q"} <= set(models):
            c[m]["oracle_E004M_or_E004Q"] = mean(max(x, y) for x, y in zip(v["E004M"], v["E004Q"]))
    # recall@5 hit-set overlap (hit = full recall 1.0; partial counted separately)
    hit = {e: {k for k, x in zip(order, vec(e, s, "doc_recall_at_5")) if x >= 1 - 1e-12} for e in models}
    c["recall5_full_hit_sets"] = {e: len(h) for e, h in hit.items()}
    if {"E004M", "E004Q"} <= set(models):
        c["recall5_full_hit_overlap"] = {"both_E004M_E004Q": len(hit["E004M"] & hit["E004Q"]), "only_E004M": len(hit["E004M"] - hit["E004Q"]),
                                         "only_E004Q": len(hit["E004Q"] - hit["E004M"]),
                                         "neither": len(set(order) - hit["E004M"] - hit["E004Q"]),
                                         "E000_hit_lost_by_E004M": len(hit["E000"] - hit["E004M"]),
                                         "E000_hit_lost_by_E004Q": len(hit["E000"] - hit["E004Q"])}
    out["complementarity"][s] = c

# escalation (descriptive only): E000 top-1 cosine as a hypothetical confidence signal
top1 = {k: G.leg(rows["E000"][k], "final")[0][1] for k in order}
if all(isinstance(v, (int, float)) for v in top1.values()):
    s = "docs_from_top10_chunks"
    fail = {k: per["E000"][k][s]["metrics"]["doc_ndcg_linear_at_10"] < 0.5 for k in order}
    pos = [top1[k] for k in order if fail[k]]
    neg = [top1[k] for k in order if not fail[k]]
    auc = sum((p < n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg)) if pos and neg else None
    esc = {}
    for e in [m for m in models if m != "E000"]:
        curve = []
        for frac in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0):
            n = round(frac * len(order))
            low = set(sorted(order, key=lambda k: top1[k])[:n])
            val = mean(per[e][k][s]["metrics"]["doc_ndcg_linear_at_10"] if k in low else per["E000"][k][s]["metrics"]["doc_ndcg_linear_at_10"]
                       for k in order)
            curve.append({"escalated_share": frac, "escalated_queries": n, "ndcg10_A": val})
        esc[e] = curve
    out["escalation_descriptive"] = {
        "signal": "E000 top-1 cosine (lower = escalate); failure = E000 nDCG@10(A) < 0.5", "e000_failures": sum(fail.values()),
        "auc_low_score_predicts_failure": auc, "curves": esc,
        "caveat": "in-sample on 73 Dev queries; threshold not tuned/validated; no router built; not a model choice"}

out["truncation"] = {e: json.loads((EV / "truncation" / f"gcp_{e}.json").read_text("utf-8"))["truncated_count"] if e != "E000" else
                     json.loads((EV / "truncation" / "gcp_E000_nhm6k.json").read_text("utf-8"))["truncated_count"] for e in models}
rt = {}
for e in models:
    rec = json.loads((RUNS[e] / ("exp_receipt.json" if e != "E000" else "e000_receipt.json")).read_text("utf-8")) \
        if (RUNS[e] / ("exp_receipt.json" if e != "E000" else "e000_receipt.json")).exists() else None
    ev = EV / "eval" / f"{e}.json"
    r = json.loads(ev.read_text("utf-8"))["runtime"] if ev.exists() else None
    if r is None and rec:  # E000@GCP: no generalized eval file; take the same fields from its own receipt
        lat = rec["inference"]["latency_ms"]
        r = {"index_build_timing_s": rec["index"].get("timing"), "memory_after": rec["inference"].get("memory_after"),
             "latency_ms_encode_search_authorize": G.stats(lat) if isinstance(lat, list) else lat}
    rt[e] = {"cpu_model": rec["runtime_profile"]["cpu_model"] if rec else None,
             "build": r and r.get("index_build_timing_s"), "latency_ms": r and r.get("latency_ms_encode_search_authorize"),
             "rss_bytes": r and (r.get("memory_after") or {}).get("rss_bytes")}
out["runtime"] = rt
(EV / "B3_ANALYSIS.json").write_text(json.dumps(out, indent=1, sort_keys=True), "utf-8")
summ = {p: {m: (round(v["docs_from_top10_chunks"][m]["absolute"], 4), [round(x, 4) for x in v["docs_from_top10_chunks"][m]["paired_bootstrap_95"]])
            for m in M} for p, v in out["pairs"].items()}
print(json.dumps({"pairs_A": summ, "complementarity_A": out["complementarity"]["docs_from_top10_chunks"],
                  "escalation": {k: v for k, v in out.get("escalation_descriptive", {}).items() if k != "curves"}}, indent=1))
