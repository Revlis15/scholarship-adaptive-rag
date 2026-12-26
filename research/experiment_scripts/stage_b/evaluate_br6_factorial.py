"""SL26-RP1-BR6-FACTORIAL-EVAL-V1: B-R6 2x2 factorial (chunking x reranking), Dev only, exploratory. Written and frozen
before the C11 execution produced results (owner-approved protocol amendment, 16/12/2026).

Cells: C00 E004M dense (B-R1 dense control, RP1 gate)            C01 R30 on E004M (B-R2 sl-research-rp-ctn74, D30 gate)
       C10 TOK512 dense (B-R5 sl-research-rp-vq2qv, B-R5 gate)    C11 R30 on TOK512 (B-R6, gate below)
C11 gate (before any QREL): UPLOAD_RECEIPT digests; summary PASS (config digest = local config, probes, staging, run,
output integrity); receipt COMPLETED, rerank_depth 30, pairs 2190; control lists canonically identical to C10 (B-R5 dense);
treatment = the frozen depth-30 rules of the B-R2 evaluator against the TOK512 chunk set (C11 has no hydration step: a
hydrate_ms of 0 is supplied for the timing-key check only).
Science: frozen V5 evaluate/compare (wave1.paired: 10 000 resamples, Random(1103), percentile CI95). Because every call
of wave1.paired draws from Random(1103) with n = 73, all comparisons resample the SAME query indices. Interaction per query
I_i = (C11_i - C10_i) - (C01_i - C00_i), mean + CI95 with the same bootstrap (verified by an explicit index resampling).
Usage: evaluate_br6_factorial.py --c11 <run> --c11-config <cfg> --b-r1 <B-R1 main> --d30 <B-R2 main> --c10 <B-R5 run>
       --c10-config <cfg> --chunks <TOK512 chunks.jsonl> --truncation <br6_truncation_profile.json> --out <new dir>
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import statistics as st
import sys
from pathlib import Path
from random import Random

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate_br5_tok512 as B5  # noqa: E402
import evaluate_research_rp1 as RP1E  # noqa: E402
import evaluate_research_rp1_d30 as D30E  # noqa: E402

V5 = RP1E.V5
VERSION = "SL26-RP1-BR6-FACTORIAL-EVAL-V1"
CELLS = ("C00", "C01", "C10", "C11")
PRIMARY = ("docs_from_top10_chunks", "doc_ndcg_linear_at_10")
COMPARISONS = (("C11", "C00", "combined vs fixed dense"), ("C11", "C10", "reranking on TOK512"),
               ("C11", "C01", "chunking under reranking"), ("C01", "C00", "reranking on fixed chunking"),
               ("C10", "C00", "token chunking without reranking"))


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def gate_c11(run: Path, cfg_path: Path, chunks: Path, c10: dict, qids: set) -> tuple[dict, dict]:
    up = json.loads((run / "UPLOAD_RECEIPT.json").read_bytes())
    for name, v in up.items():
        if sha((run / name).read_bytes()) != v["sha256"]:
            V5.fail("c11", "FILE_DIGEST", name)
    cfg_raw = cfg_path.read_bytes()
    cfg = json.loads(cfg_raw)
    s = json.loads((run / "summary.json").read_bytes())
    if s["status"] != "PASS" or s.get("output_integrity") != "PASS" or s["config"]["sha256"] != sha(cfg_raw) or \
            any(v not in ("PASS", "COMPLETED") for v in s["steps"].values()) or cfg["experiment"] != "E041R-RP1-TOK512-D30":
        V5.fail("c11", "SUMMARY")
    if json.loads((run / "scope_probes.json").read_bytes())["status"] != "PASS":
        V5.fail("c11", "PROBES")
    rec = json.loads((run / "run_receipt.json").read_bytes())
    if rec["status"] != "COMPLETED" or rec["rerank_depth"] != 30 or rec["pairs"] != 73 * 30 or rec["qrel_in_runtime"] is not False:
        V5.fail("c11", "RECEIPT")
    if sha(chunks.read_bytes()) != cfg["expect"]["chunks_jsonl_sha256"]:
        V5.fail("c11", "CHUNK_SET")
    chunk_doc = {r["chunk_id"]: r["document_id"] for r in B5.jsonl(chunks)}
    rows = {}
    for r in B5.jsonl(run / "rankings.jsonl"):
        q = r["qid"]
        if q in rows or q not in c10:
            V5.fail("c11", "QID", q)
        if V5.canonical(r["chunk_top50"]) != V5.canonical(c10[q]["chunk_top50"]) or \
                V5.canonical(r["chunk_top10"]) != V5.canonical(c10[q]["chunk_top10"]):
            V5.fail("c11", "CONTROL_NOT_C10", q)
        chk = copy.deepcopy(r)
        chk["rerank"]["timing"].setdefault("hydrate_ms", 0.0)
        D30E.check_treatment_depth(chk, [x["chunk_id"] for x in r["chunk_top50"]], chunk_doc)
        rows[q] = r
    if set(rows) != qids:
        V5.fail("c11", "QID_SET")
    return rows, rec


def boot_indices(n: int, reps: int = 10_000) -> list:
    rng = Random(1103)
    return [[math.floor(rng.random() * n) for _ in range(n)] for _ in range(reps)]


def main() -> int:
    ap = argparse.ArgumentParser()
    for k in ("c11", "c11-config", "b-r1", "d30", "c10", "c10-config", "chunks", "truncation", "out"):
        ap.add_argument(f"--{k}", type=Path, required=True)
    a = ap.parse_args()
    b1, b1_rec, qids, _ = RP1E.gate(a.b_r1)
    d30, d30_rec, q2, _ = D30E.gate(a.d30)
    c10, c10_rec, _ = B5.gate_treatment(a.c10, a.c10_config, a.chunks, qids)
    c11, c11_rec = gate_c11(a.c11, a.c11_config, a.chunks, c10, qids)
    if q2 != qids:
        V5.fail("cells", "QID_SET")
    c01_control_same = sum([x["chunk_id"] for x in d30[q]["chunk_top50"]] == [x["chunk_id"] for x in b1[q]["chunk_top50"]] for q in qids)
    trunc = json.loads(a.truncation.read_bytes())
    trunc_q = trunc["C11_tok512_R30"]["per_query_truncated"]
    c11_trunc = {q: c11[q]["rerank"]["pairs_truncated"] for q in qids}
    trunc_match = sum(trunc_q[q] == c11_trunc[q] for q in qids)
    # ------------------------------------------------------------ science (QREL only after every gate)
    import evaluate_exp_gcp as G
    grades = G.qrels()[0]
    Q = sorted(qids)
    docs = {"C00": {q: [x["document_id"] for x in b1[q]["chunk_top50"]] for q in Q},
            "C01": {q: [x["document_id"] for x in d30[q]["rerank"]["chunk_top50"]] for q in Q},
            "C10": {q: [x["document_id"] for x in c10[q]["chunk_top50"]] for q in Q},
            "C11": {q: [x["document_id"] for x in c11[q]["rerank"]["chunk_top50"]] for q in Q}}
    ev = {c: {q: V5.evaluate(docs[c][q], grades[q]) for q in Q} for c in CELLS}

    def val(c, q, s=PRIMARY[0], m=PRIMARY[1]):
        return ev[c][q][s]["metrics"][m]

    def cmp(t, c):
        return V5.compare({q: {"control": ev[c][q], "treatment": ev[t][q]} for q in Q}, len(Q))

    means = {c: {s: {m: sum(val(c, q, s, m) for q in Q) / len(Q) for m in V5.METRICS} for s in V5.SERIES} for c in CELLS}
    comparisons = {f"{t}-{c}": {"label": lab, **cmp(t, c)} for t, c, lab in COMPARISONS}
    # interaction (same resampled query indices for all four cells)
    from wave1 import paired
    inter = {}
    idx = boot_indices(len(Q))
    for s in V5.SERIES:
        inter[s] = {}
        for m in V5.METRICS:
            cur = [val("C11", q, s, m) - val("C10", q, s, m) for q in Q]
            par = [val("C01", q, s, m) - val("C00", q, s, m) for q in Q]
            p = paired(cur, par)
            I = [x - y for x, y in zip(cur, par)]
            manual = sorted(sum(I[i] for i in ix) / len(I) for ix in idx)
            inter[s][m] = {"mean": p["absolute"], "ci95": p["paired_bootstrap_95"], "positive": p["improved"],
                           "negative": p["declined"], "zero": p["unchanged"],
                           "explicit_index_bootstrap_ci95": [manual[249], manual[9749]],
                           "decision": ("POSITIVE_INTERACTION_ON_DEV" if p["paired_bootstrap_95"][0] > 0 else
                                        "NEGATIVE_INTERACTION_ON_DEV" if p["paired_bootstrap_95"][1] < 0 else
                                        "NOT_ESTABLISHED (CI contains 0)")}
    pi = inter[PRIMARY[0]][PRIMARY[1]]
    if any(abs(x - y) > 1e-12 for x, y in zip(pi["ci95"], pi["explicit_index_bootstrap_ci95"])):
        V5.fail("science", "BOOTSTRAP_INDEX_MISMATCH")

    def diag(c):
        out = {}
        for s in V5.SERIES:
            out[s] = {"unique_document_depth": sum(ev[c][q][s]["unique_depth"] for q in Q) / len(Q),
                      "duplicate_share": sum(ev[c][q][s]["duplicate_rate"] for q in Q) / len(Q),
                      "unjudged_chunk_share": sum(ev[c][q][s]["unjudged_chunks"] for q in Q) / sum(ev[c][q][s]["chunk_count"] for q in Q)}
        out["candidate_coverage_at_50"] = sum(B5.coverage(docs[c][q], grades[q]) for q in Q) / len(Q)
        out["coverage_top10_chunks"] = sum(B5.coverage(docs[c][q][:10], grades[q]) for q in Q) / len(Q)
        return out

    # groups
    e4m, e4q = V5.historical(*V5.E004M_RANKINGS), V5.historical(*V5.E004Q_RANKINGS)
    sets = V5.subsets(e4m, e4q, grades)
    perfect = [q for q in Q if val("C00", q) >= 1 - 1e-12]
    med = st.median(c11_trunc.values())
    hi = [q for q in Q if c11_trunc[q] > med]
    lo = [q for q in Q if c11_trunc[q] <= med]

    def group(gq):
        if not gq:
            return {"n": 0}
        out = {"n": len(gq), "mean_ndcg10_A": {c: sum(val(c, q) for q in gq) / len(gq) for c in CELLS}}
        for t, c, _ in COMPARISONS:
            d = [val(t, q) - val(c, q) for q in gq]
            out[f"{t}-{c}"] = {"mean": sum(d) / len(d), "improved": sum(x > 1e-14 for x in d),
                               "declined": sum(x < -1e-14 for x in d), "unchanged": sum(abs(x) <= 1e-14 for x in d)}
        I = [(val("C11", q) - val("C10", q)) - (val("C01", q) - val("C00", q)) for q in gq]
        out["interaction_mean"] = sum(I) / len(I)
        return out

    groups = {"ranking_failure_11": group(sets["ranking_failure_11"]), "stage_a_15": group(sets["stage_a_15"]),
              "dense_perfect_C00": group(perfect), f"truncation_high_gt_median_{med:g}": group(hi),
              f"truncation_low_le_median_{med:g}": group(lo)}
    eps = 1e-14
    only_combo = [q for q in Q if val("C11", q) > val("C00", q) + eps and val("C01", q) <= val("C00", q) + eps
                  and val("C10", q) <= val("C00", q) + eps]
    combo_lost = [q for q in Q if (val("C01", q) > val("C00", q) + eps or val("C10", q) > val("C00", q) + eps)
                  and val("C11", q) <= val("C00", q) + eps]
    combo_below_best_single = [q for q in Q if val("C11", q) < max(val("C01", q), val("C10", q)) - eps]
    # association (not causation): truncated pairs vs rerank gain on TOK512, Spearman rank correlation
    def ranks(v):
        o = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(o):
            j = i
            while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
                j += 1
            for k in range(i, j + 1):
                r[o[k]] = (i + j) / 2
            i = j + 1
        return r

    def spearman(x, y):
        rx, ry = ranks(x), ranks(y)
        mx, my = st.mean(rx), st.mean(ry)
        num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
        den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
        return num / den if den else None

    gain = [val("C11", q) - val("C10", q) for q in Q]
    tr = [c11_trunc[q] for q in Q]
    fwd = c11_rec["rerank_forward_seconds"]
    rep = {"version": VERSION, "dev_only": True, "exploratory": True, "protocol": "owner-approved amendment after B-R5, before B-R6 results",
           "cells": {"C00": "E004M dense (B-R1 control)", "C01": "R30 on E004M (B-R2 ctn74)", "C10": "TOK512 dense (B-R5 vq2qv)",
                     "C11": f"R30 on TOK512 (B-R6 {json.loads((a.c11 / 'summary.json').read_bytes())['execution']})"},
           "gates": {"C00": "PASS", "C01": "PASS", "C10": "PASS", "C11": "PASS",
                     "C01_dense_control_equals_C00_ids": c01_control_same,
                     "C11_truncated_pairs_match_offline_profile_queries": trunc_match},
           "means": means, "comparisons": comparisons, "interaction": inter,
           "diagnostics": {c: diag(c) for c in CELLS}, "groups": groups,
           "patterns": {"only_combination_improves_over_C00": only_combo, "combination_loses_single_gain": combo_lost,
                        "C11_below_best_single_cell": len(combo_below_best_single)},
           "truncation_association": {"spearman_truncated_pairs_vs_C11_minus_C10_ndcg10": spearman(tr, gain),
                                      "note": "association only; truncation is confounded with chunk length and query"},
           "runtime": {"C11": {"rerank_forward_seconds": fwd, "padded_tokens": c11_rec["padded_tokens"],
                               "padded_tokens_per_forward_second": c11_rec["padded_tokens_per_forward_second"],
                               "pairs_truncated": c11_rec["pairs_truncated"], "pair_tokens": c11_rec["pair_tokens_before_truncation"],
                               "query_loop_wall_seconds": c11_rec["query_loop_wall_seconds"],
                               "rerank_stage_latency_ms": c11_rec["latency_total_ms"]["rerank_stage"],
                               "reranker_load_seconds": (c11_rec.get("reranker_runtime") or {}).get("load_seconds"),
                               "memory": c11_rec["memory"]},
                       "C01": {"rerank_forward_seconds": d30_rec["rerank_forward_seconds"], "padded_tokens": d30_rec["padded_tokens"],
                               "padded_tokens_per_forward_second": d30_rec["padded_tokens_per_forward_second"],
                               "pairs_truncated": d30_rec["pairs_truncated"], "latency_total_ms": d30_rec["latency_total_ms"]},
                       "C10": {"latency_total_ms": c10_rec["latency_total_ms"]}},
           "per_query_ndcg10_A": {q: {c: val(c, q) for c in CELLS} for q in Q},
           "per_query_c11_truncated_pairs": c11_trunc}
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "br6_factorial_evaluation.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str), "utf-8")
    for c in CELLS:
        A, B = means[c]["docs_from_top10_chunks"], means[c]["unique_docs_from_top50_chunks"]
        print(f"{c} A " + " ".join(f"{m[4:8]} {A[m]:.4f}" for m in V5.METRICS) + " | B " + " ".join(f"{m[4:8]} {B[m]:.4f}" for m in V5.METRICS))
    for k, c in comparisons.items():
        for s in V5.SERIES:
            print(f"{k} {s[:6]} " + " ".join(
                f"{m[4:8]} {c[s][m]['absolute']:+.4f}({c[s][m]['relative'] if isinstance(c[s][m]['relative'], str) else round(100 * c[s][m]['relative'], 2)}%)"
                f"[{c[s][m]['paired_bootstrap_95'][0]:+.3f},{c[s][m]['paired_bootstrap_95'][1]:+.3f}]"
                f"{c[s][m]['improved']}/{c[s][m]['declined']}/{c[s][m]['unchanged']}" for m in V5.METRICS))
    print(json.dumps({"interaction": inter, "gates": rep["gates"], "groups": groups, "patterns": rep["patterns"],
                      "assoc": rep["truncation_association"], "diag": rep["diagnostics"]}, default=str))
    print("sha256", sha((a.out / "br6_factorial_evaluation.json").read_bytes()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
