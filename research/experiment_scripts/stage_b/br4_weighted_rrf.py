"""SL26-RP1-BR4-WRRF-V1: B-R4 Weighted RRF, OFFLINE REPLAY from the E021H@GCP component rankings (no inference). Dev only.

Source: E021H official GCP run (execution sl-research-b2-wnb6q; b4_official/runs/E021H), hybrid_rrf on the child index
sl26-gcp-wave3-e021h-e004m-ext-v1 built from the E004M vpzbb parent (same chunk IDs / member / content digests).
Each row stores the component legs: dense top-50 (cosine), lexical BM25 top-50 (k1 1.2, b 0.75), fused top-50.

Historical fusion policy (exp_gcp.search + sarag.pipeline.retrieval.rrf): score(c) = sum over legs in order (dense, bm25)
of 1 / (60 + rank); order by (-score, chunk_id ascending); keep the top 50 (fused depth = dense_k = 50).
Weighted RRF (this script): score(c) = sum over legs with w > 0, in the same order, of w * (1 / (60 + rank)); same order
and depth. A zero-weight leg contributes nothing — its candidates are not added. 0.5 is a power of two, so W50 equals the
historical (unweighted) fusion bit-for-bit and must reproduce E021H exactly; W100 must reproduce the dense control.

Gates (before the QREL): E021H file digests (UPLOAD_RECEIPT + _collected), summary PASS, exactly the 73 Dev QIDs, every leg
candidate in the sealed E004M membership with the same document mapping, leg depths 50/50/50, leg orders consistent with the
historical policies, index identity of E021H is the child of vpzbb with identical member/content/chunk digests; dense leg
vs the B-R1 dense control (RP1 gated); historical RRF replay = E021H fused leg = E021H chunk_top50.
Science: e000_metrics via evaluate_e041r_v5 (evaluate, compare = wave1.paired 10 000 / Random(1103), classify, subsets).
Usage: br4_weighted_rrf.py --e021h <run dir> --b-r1 <B-R1 main dir> --out <new dir>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate_research_rp1 as RP1E  # noqa: E402

V5 = RP1E.V5
VERSION = "SL26-RP1-BR4-WRRF-V1"
RRF_K, DEPTH = 60, 50
GRID = {"DENSE": (1.00, 0.00), "W90": (0.90, 0.10), "W75": (0.75, 0.25), "W60": (0.60, 0.40), "EQUAL": (0.50, 0.50),
        "W25": (0.25, 0.75), "BM25": (0.00, 1.00)}  # dense / BM25, predefined by the owner brief; never changed
E021H_EXPECT = {"execution": "sl-research-b2-wnb6q", "index_id": "sl26-gcp-wave3-e021h-e004m-ext-v1",
                "member_digest": "44fcd0521829118695cf5a7f1acc4815d2393bbd903e1a228a7ba15d50ab62ef",
                "content_digest": "390b27b08ebb60d1250791f8984aea0e50dc4f38950e974f82e8475f89a8d5ab",
                "chunk_ids_sha256": "346c09f7ecd587d7cee01c1a5d634e05f90f4c4da0d6b77d69691b1e6489ee0a",
                "parent_checkpoint_json_sha256": "b0f58527d61c38d373089423eb136d8fc9a74636f13a4e15d71ad075fdde5ba3",
                "pipeline_config_hash": "6099c5e59ddd19f272e6cdae513e0148c7dfaefbcad5d4598a7753015612eda4"}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def wrrf(dense: list, bm25: list, wd: float, wb: float) -> list:
    scores: dict[str, float] = {}
    for w, leg in ((wd, dense), (wb, bm25)):
        if w == 0:
            continue
        for rank, cid in enumerate(leg, start=1):
            scores[cid] = scores.get(cid, 0.0) + w * (1.0 / (RRF_K + rank))
    return [cid for cid, _ in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))][:DEPTH]


def historical_rrf(dense: list, bm25: list) -> list:
    scores: dict[str, float] = {}
    for leg in (dense, bm25):
        for rank, cid in enumerate(leg, start=1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:DEPTH]


def gate_e021h(run: Path, qids: set, chunk_doc: dict) -> dict:
    up = json.loads((run / "UPLOAD_RECEIPT.json").read_bytes())
    col = json.loads((run / "_collected.json").read_bytes())
    for name in ("rankings.jsonl", "exp_receipt.json", "exp_summary.json"):
        d = sha((run / name).read_bytes())
        if up[name]["sha256"] != d or col["files"][name] != d:
            V5.fail("e021h", "FILE_DIGEST", name)
    if col["execution"] != E021H_EXPECT["execution"] or json.loads((run / "exp_summary.json").read_bytes()).get("status") != "PASS":
        V5.fail("e021h", "SUMMARY")
    rec = json.loads((run / "exp_receipt.json").read_bytes())
    ix = rec["index"]
    if (ix["index_id"], ix["member_digest"], ix["content_digest"], ix["chunk_ids_sha256"], ix["chunks"]) != (
            E021H_EXPECT["index_id"], E021H_EXPECT["member_digest"], E021H_EXPECT["content_digest"],
            E021H_EXPECT["chunk_ids_sha256"], 438) or rec["parent"]["checkpoint_json_sha256"] != E021H_EXPECT["parent_checkpoint_json_sha256"] \
            or rec["expect"]["pipeline_config_hash"] != E021H_EXPECT["pipeline_config_hash"] or rec["expect"]["parent"] != "E004M":
        V5.fail("e021h", "INDEX_IDENTITY")
    rows = {}
    for line in (run / "rankings.jsonl").read_text("utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r["qid"] in rows:
                V5.fail("e021h", "DUPLICATE_QID")
            rows[r["qid"]] = r
    if set(rows) != qids:
        V5.fail("e021h", "QID_SET")
    for q, r in rows.items():
        if r["status"] != "OK" or r["retrieval_mode"] != "hybrid_rrf":
            V5.fail("e021h", "ROW_STATUS", q)
        legs = r["legs"]
        for name, key in (("dense", "cosine"), ("lexical", "score"), ("fused", "score")):
            leg = legs[name]
            ids = [x["chunk_id"] for x in leg]
            if len(leg) != DEPTH or len(set(ids)) != DEPTH:
                V5.fail("e021h", "LEG_DEPTH", f"{q} {name}")
            for x in leg:
                if x["chunk_id"] not in chunk_doc or x["document_id"] != chunk_doc[x["chunk_id"]]:
                    V5.fail("e021h", "MEMBERSHIP", f"{q} {name}")
            if any(a[key] < b[key] for a, b in zip(leg, leg[1:])):
                V5.fail("e021h", "LEG_ORDER", f"{q} {name}")
        if [x["chunk_id"] for x in r["chunk_top50"]] != [x["chunk_id"] for x in legs["fused"]]:
            V5.fail("e021h", "FINAL_IS_NOT_FUSED", q)
    return rows


def top10_docs(chunks: list, chunk_doc: dict) -> list:
    return list(dict.fromkeys(chunk_doc[c] for c in chunks[:10]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--e021h", type=Path, required=True)
    ap.add_argument("--b-r1", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    b1, _, qids, _ = RP1E.gate(a.b_r1)
    chunk_doc = json.loads(RP1E.MEMBERSHIP[0].read_bytes())["chunks"]
    e = gate_e021h(a.e021h, qids, chunk_doc)
    # ---- parity (before the QREL)
    par = {"dense_leg_vs_b1_control": {"same_ids_order": 0, "max_abs_cosine_delta": 0.0},
           "historical_rrf_replay_vs_fused_leg": {"ids_order": 0, "max_abs_score_delta": 0.0},
           "W50_vs_e021h_final": 0, "W100_vs_dense_leg": 0, "of": len(qids)}
    dense, bm25 = {}, {}
    for q in sorted(qids):
        r = e[q]
        dense[q] = [x["chunk_id"] for x in r["legs"]["dense"]]
        bm25[q] = [x["chunk_id"] for x in r["legs"]["lexical"]]
        ctrl = b1[q]["chunk_top50"]
        par["dense_leg_vs_b1_control"]["same_ids_order"] += dense[q] == [x["chunk_id"] for x in ctrl]
        par["dense_leg_vs_b1_control"]["max_abs_cosine_delta"] = max(
            [par["dense_leg_vs_b1_control"]["max_abs_cosine_delta"]] +
            [abs(x["cosine"] - y["cosine"]) for x, y in zip(r["legs"]["dense"], ctrl)])
        hist = historical_rrf(dense[q], bm25[q])
        fused = r["legs"]["fused"]
        par["historical_rrf_replay_vs_fused_leg"]["ids_order"] += [c for c, _ in hist] == [x["chunk_id"] for x in fused]
        par["historical_rrf_replay_vs_fused_leg"]["max_abs_score_delta"] = max(
            [par["historical_rrf_replay_vs_fused_leg"]["max_abs_score_delta"]] +
            [abs(s - x["score"]) for (_, s), x in zip(hist, fused)])
        par["W50_vs_e021h_final"] += wrrf(dense[q], bm25[q], 0.5, 0.5) == [x["chunk_id"] for x in r["chunk_top50"]]
        par["W100_vs_dense_leg"] += wrrf(dense[q], bm25[q], 1.0, 0.0) == dense[q]
    n = len(qids)
    if not (par["dense_leg_vs_b1_control"]["same_ids_order"] == n and par["historical_rrf_replay_vs_fused_leg"]["ids_order"] == n
            and par["W50_vs_e021h_final"] == n and par["W100_vs_dense_leg"] == n):
        V5.fail("parity", "REPLAY_PARITY", json.dumps(par))
    rank = {name: {q: wrrf(dense[q], bm25[q], *w) for q in sorted(qids)} for name, w in GRID.items()}
    # ---- science (QREL after the complete gate)
    import evaluate_exp_gcp as G
    grades = G.qrels()[0]
    ev = {name: {q: V5.evaluate([chunk_doc[c] for c in rank[name][q]], grades[q]) for q in sorted(qids)} for name in GRID}

    def cmp(t, c):
        return V5.compare({q: {"control": ev[c][q], "treatment": ev[t][q]} for q in sorted(qids)}, n)

    e4m, e4q = V5.historical(*V5.E004M_RANKINGS), V5.historical(*V5.E004Q_RANKINGS)
    sets = V5.subsets(e4m, e4q, grades)
    ndcg = lambda name, q: ev[name][q]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"]  # noqa: E731
    perfect = sorted(q for q in qids if ndcg("DENSE", q) >= 1 - 1e-12)
    rep = {"version": VERSION, "kind": "OFFLINE_REPLAY of E021H@GCP component legs (not a new execution)", "dev_only": True,
           "grid_dense_bm25": GRID, "rrf_k": RRF_K, "depth": DEPTH, "parity": par, "configs": {}}
    for name in GRID:
        pos_cov, rescue_lex, rescue_dense, loss, rq_lex, rq_dense, lq = [], 0, 0, 0, 0, 0, 0
        for q in sorted(qids):
            pos = {d for d, g in grades[q].items() if g > 0}
            pos_cov.append(len(pos & {chunk_doc[c] for c in rank[name][q]}) / len(pos))
            t, dn, bm = (set(top10_docs(rank[x][q], chunk_doc)) & pos for x in (name, "DENSE", "BM25"))
            lex_only = (t - dn) & {chunk_doc[c] for c in bm25[q]}  # positive in config top-10 docs, absent from dense top-10
            den_only = (t - bm) & {chunk_doc[c] for c in dense[q]}  # positive in config top-10 docs, absent from BM25 top-10
            lost = dn - t  # positive in dense top-10 docs lost by the configuration
            rescue_lex += len(lex_only); rq_lex += bool(lex_only)  # noqa: E702
            rescue_dense += len(den_only); rq_dense += bool(den_only)  # noqa: E702
            loss += len(lost); lq += bool(lost)  # noqa: E702
        diag = {}
        for s in ("docs_from_top10_chunks", "unique_docs_from_top50_chunks"):
            diag[s] = {"unique_document_depth": sum(ev[name][q][s]["unique_depth"] for q in qids) / n,
                       "duplicate_share": sum(ev[name][q][s]["duplicate_rate"] for q in qids) / n,
                       "unjudged_chunk_share": sum(ev[name][q][s]["unjudged_chunks"] for q in qids) /
                       sum(ev[name][q][s]["chunk_count"] for q in qids)}
        grp = {}
        for gname, gq in (("ranking_failure_11", sets["ranking_failure_11"]), ("stage_a_15", sets["stage_a_15"]),
                          ("dense_perfect", perfect)):
            d = [ndcg(name, q) - ndcg("DENSE", q) for q in gq]
            grp[gname] = {"n": len(gq), "mean_delta_ndcg10": sum(d) / len(d) if d else None,
                          "improved": sum(x > 1e-14 for x in d), "declined": sum(x < -1e-14 for x in d),
                          "unchanged": sum(abs(x) <= 1e-14 for x in d)}
        rep["configs"][name] = {
            "weights_dense_bm25": GRID[name],
            "vs_dense": cmp(name, "DENSE") if name != "DENSE" else None,
            "vs_equal": cmp(name, "EQUAL") if name != "EQUAL" else None,
            "means": {s: {m: sum(ev[name][q][s]["metrics"][m] for q in qids) / n for m in V5.METRICS} for s in V5.SERIES},
            "candidate_coverage_at_50": sum(pos_cov) / n, "diagnostics": diag,
            "top10_doc_flows_vs_dense_and_bm25": {
                "lexical_rescue_docs": rescue_lex, "lexical_rescue_queries": rq_lex,
                "dense_rescue_docs": rescue_dense, "dense_rescue_queries": rq_dense,
                "fusion_loss_docs": loss, "fusion_loss_queries": lq,
                "definition": "Series A top-10 docs; lexical rescue = positive doc in the config top-10 not in the dense-only "
                              "top-10 and present in the BM25 top-50 leg; dense rescue = positive doc in the config top-10 not "
                              "in the BM25-only top-10 and present in the dense top-50 leg; fusion loss = positive doc in the "
                              "dense-only top-10 missing from the config top-10"},
            "groups_vs_dense": grp,
            "per_query_ndcg10_A": {q: ndcg(name, q) for q in sorted(qids)}}
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "br4_weighted_rrf.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str), "utf-8")
    print(json.dumps({"parity": par}))
    for name, c in rep["configs"].items():
        A = c["means"]["docs_from_top10_chunks"]
        line = f"{name:6s} R@5 {A['doc_recall_at_5']:.4f} MRR {A['doc_mrr_best_at_10']:.4f} nDCG {A['doc_ndcg_linear_at_10']:.4f}"
        if c["vs_dense"]:
            x = c["vs_dense"]["docs_from_top10_chunks"]
            line += " | vsD " + " ".join(f"{m[4:8]} {x[m]['absolute']:+.4f}[{x[m]['paired_bootstrap_95'][0]:+.3f},"
                                         f"{x[m]['paired_bootstrap_95'][1]:+.3f}]{x[m]['improved']}/{x[m]['declined']}/{x[m]['unchanged']}"
                                         for m in V5.METRICS)
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
