"""B4 POST-HOC diagnostics + consolidated Stage A table (Dev only; written after B4 results; outside the frozen plan of doc 82).
Uses the frozen V1 scoring read-only. No new evaluation criterion, no tuning, QREL unchanged; the 15-query set is a diagnostic
view, never a tuning split.

  1. failure taxonomy on the 15 queries where neither E004M nor E004Q reaches full Recall@5 (Series A), per system
     E004M, E004Q, E021H, E021O, E021T: NO_RELEVANT_IN_CANDIDATES / PARTIAL_CANDIDATES / ALL_IN_TOP50_NOT_ALL_IN_TOP5 /
     FULL_HIT, duplicate chunks in top-10, unjudged documents in top-5, candidate-vs-final change vs E004M;
  2. E021H leg analysis (all 73 queries and the 15): lexical rescue, dense rescue, fusion loss;
  3. consolidated Stage A metrics A/B for the 12 logical experiments with category labels.
usage (from phase11_research_initialization, PYTHONPATH=<source>/src): python -s gcp_stage_a_20261209/scripts/b4_analysis.py"""

import json
import sys
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate_exp_gcp as G  # noqa: E402

STAGE = HERE.parent
B2, B4 = STAGE / "evidence/b2_official", STAGE / "evidence/b4_official"
assert G.sha_file(HERE / "evaluate_exp_gcp.py") == "13ffe0aaa3276dd6747951c347927ef29f952c40def67e42c64d5f86a20b0f0f"
RUN = {"E000": STAGE / "evidence/e000_official/gcp_evidence", **{e: B2 / "runs" / e for e in ("E011S", "E011O", "E001", "E001L", "E002R", "E004M", "E004Q")},
       **{e: B4 / "runs" / e for e in ("E021H", "E021O", "E021T")}}
A, B = "docs_from_top10_chunks", "unique_docs_from_top50_chunks"
q, _ = G.qrels()
rows = {e: G.read_rows(p / "rankings.jsonl", gcp=True) for e, p in RUN.items() if (p / "rankings.jsonl").exists()}
rows["E003D"] = G.replay_rows(rows["E000"])
order = list(rows["E000"])
per = {e: G.score_rows(r, q, replay=(e == "E003D"))[0] for e, r in rows.items()}


def pos(k):
    return {d for d, g in q[k].items() if g > 0}


def docs(chunks):
    return list(dict.fromkeys(c["document_id"] for c in chunks))


def full5(e, k):
    return per[e][k][A]["metrics"]["doc_recall_at_5"] >= 1 - 1e-12


def classify(e, k):
    P = pos(k)
    d50 = set(docs(rows[e][k]["chunk_top50"]))
    top5 = set(docs(rows[e][k]["chunk_top10"])[:5])
    inc = P & d50
    if not inc:
        c = "NO_RELEVANT_IN_CANDIDATES"
    elif inc != P:
        c = "PARTIAL_CANDIDATES"
    elif not P <= top5:
        c = "ALL_IN_TOP50_NOT_ALL_IN_TOP5"
    else:
        c = "FULL_HIT"
    t10 = rows[e][k]["chunk_top10"]
    return {"class": c, "relevant": len(P), "relevant_in_top50": len(inc), "relevant_in_top5": len(P & top5),
            "duplicate_chunks_top10": len(t10) - len(set(c_["document_id"] for c_ in t10)),
            "unjudged_docs_top5": sum(d not in q[k] for d in top5),
            "recall5": per[e][k][A]["metrics"]["doc_recall_at_5"], "ndcg10": per[e][k][A]["metrics"]["doc_ndcg_linear_at_10"]}


out = {"schema": "sl26-b4-posthoc-v1", "post_hoc": True, "dev_only": True,
       "note": "diagnostic only; 15-query set is not a tuning split; QREL unchanged; unjudged != irrelevant"}
fail15 = [k for k in order if not full5("E004M", k) and not full5("E004Q", k)]
assert len(fail15) == 15, len(fail15)
SYS = [e for e in ("E004M", "E004Q", "E021H", "E021O", "E021T") if e in rows]
tax = {k: {e: classify(e, k) for e in SYS} for k in fail15}
for k in fail15:
    for e in SYS[2:]:
        m, t = tax[k]["E004M"], tax[k][e]
        t["vs_E004M"] = {"candidates": t["relevant_in_top50"] - m["relevant_in_top50"], "top5": t["relevant_in_top5"] - m["relevant_in_top5"],
                         "candidate_improved_final_not": t["relevant_in_top50"] > m["relevant_in_top50"] and t["relevant_in_top5"] <= m["relevant_in_top5"]}
out["failure_queries"] = fail15
out["failure_taxonomy"] = tax
out["failure_class_counts"] = {e: {c: sum(tax[k][e]["class"] == c for k in fail15) for c in
                                   ("NO_RELEVANT_IN_CANDIDATES", "PARTIAL_CANDIDATES", "ALL_IN_TOP50_NOT_ALL_IN_TOP5", "FULL_HIT")} for e in SYS}
out["failure_set_rescued_full_r5"] = {e: sum(tax[k][e]["class"] == "FULL_HIT" for k in fail15) for e in SYS[2:]}
out["failure_set_mean_ndcg_A"] = {e: mean(tax[k][e]["ndcg10"] for k in fail15) for e in SYS}

if "E021H" in rows:  # leg analysis
    def legdocs(k, leg, n):
        return docs([{"document_id": c["document_id"]} for c in rows["E021H"][k]["legs"][leg]])[:n]
    res = {}
    for name, ks in (("all73", order), ("fail15", fail15)):
        lex = dense = loss = lex_only_q = 0
        for k in ks:
            P = pos(k)
            d5, l5, f5 = set(legdocs(k, "dense", 5)), set(legdocs(k, "lexical", 5)), set(legdocs(k, "fused", 5))
            lex += len((P & f5) - d5)          # relevant in fused top-5 not in dense top-5 (lexical rescue)
            dense += len((P & f5) - l5)        # relevant in fused top-5 not in lexical top-5 (dense rescue)
            loss += len((P & d5) - f5)         # relevant in dense top-5 pushed out by fusion (fusion loss)
            lex_only_q += bool((P & l5) - d5)
        res[name] = {"lexical_rescue_docs": lex, "dense_rescue_docs": dense, "fusion_loss_docs": loss,
                     "queries_with_relevant_in_lexical5_not_dense5": lex_only_q, "queries": len(ks)}
    dense_eq = sum([c["chunk_id"] for c in rows["E021H"][k]["legs"]["dense"]] == [c["chunk_id"] for c in rows["E004M"][k]["chunk_top50"]] for k in order)
    res["dense_leg_equals_E004M_ranking_queries"] = dense_eq
    out["e021h_legs"] = res

CAT = {"E000": "REPLICATED_HISTORICAL (reference)", "E011S": "REPLICATED_HISTORICAL", "E011O": "REPLICATED_HISTORICAL",
       "E001": "REPLICATED_HISTORICAL", "E001L": "REPLICATED_HISTORICAL", "E002R": "REPLICATED_HISTORICAL",
       "E003D": "OFFLINE_REPLAY (local; no live latency)", "E004M": "REPLICATED_HISTORICAL (B4 controlled reference)",
       "E004Q": "REPLICATION_NOT_VERIFIED (bf16 cross-hardware limitation)", "E021H": "NEW_GCP_ONLY_COMBINATION (not replicated vs local)",
       "E021O": "NEW_GCP_ONLY_COMBINATION (not replicated vs local)", "E021T": "NEW_GCP_ONLY_COMBINATION (not replicated vs local)"}
cons = {}
for e in CAT:
    if e not in per:
        continue
    agg = {s: {m: G.aggregate([per[e][k][s]["metrics"] for k in sorted(per[e])])[m]["value"] for m in G.METRICS} for s in (A, B)}
    cons[e] = {"category": CAT[e], "metrics": agg, "shares": G.V2.series_shares(per[e]),
               "candidate_coverage_top50": mean(len(pos(k) & {d["document_id"] for d in per[e][k][B]["documents"]}) / len(pos(k))
                                                for k in order if pos(k)),
               "unique_depth_A_mean": mean(per[e][k][A]["unique_depth"] for k in order)}
    for ref in ("E000", "E004M"):
        if e != ref:
            cons[e][f"paired_vs_{ref}_A"] = {m: G.paired([per[e][k][A]["metrics"][m] for k in order], [per[ref][k][A]["metrics"][m] for k in order])
                                             for m in G.METRICS}
out["consolidated"] = cons
(B4 / "B4_POSTHOC_ANALYSIS.json").write_text(json.dumps(out, indent=1, sort_keys=True), "utf-8")
print(json.dumps({"failure_class_counts": out["failure_class_counts"], "rescued": out["failure_set_rescued_full_r5"],
                  "fail15_ndcg": out["failure_set_mean_ndcg_A"], "legs": out.get("e021h_legs")}, indent=1))
