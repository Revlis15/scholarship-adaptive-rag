"""SL26-RESEARCH-RP1-D30-EVAL-V1: offline evaluation of E041R-RP1-D30 (B-R2 R30 GCP verification), Dev only.

Integrity gate (before any QREL access):
  * published files (UPLOAD_RECEIPT digests), projection/membership pins, summary/probes/receipt (rerank_depth 30, 73 queries,
    no QREL in runtime);
  * control part of every row: the frozen V5 control rules (schema, 50 unique candidates in the sealed E004M membership,
    document mapping, dense order + SQL tie policy, top-10 prefix, latency contract);
  * treatment, depth-aware: entries 1..30 = exactly dense ranks 1..30, each with a finite float rerank_score, ordered by
    (-score, dense rank) strictly; entries 31..50 = dense ranks 31..50 in dense order with NO rerank_score key (never
    scored); membership digest of the 30 reranked IDs; pairs 30, batches 8, ties/truncation counts over the 30.
Science (unchanged, evaluate_e041r_v5): per_query, compare (wave1.paired 10 000 / Random(1103)), classify, subsets,
diagnostics; R30 vs dense control (same execution) and R30 vs R50 (B-R1 execution sl-research-rp-296ck, re-gated with the
RP1 evaluator). Parity: dense top-50 vs B-R1 (IDs, order, cosine), actual R30 vs offline replay R30 (B-R1 scores).
Usage: evaluate_research_rp1_d30.py --run <D30 main dir> --b-r1 <B-R1 main dir> --out <dir>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics as st
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate_research_rp1 as RP1E  # noqa: E402
import replay_br2_depth as REPLAY  # noqa: E402

V5 = RP1E.V5
VERSION = "SL26-RESEARCH-RP1-D30-EVAL-V1"
K = 30
TAIL_KEYS = frozenset({"chunk_id", "dense_rank", "document_id"})
PROJECTED_FORWARD_S_PER_QUERY = 18.04  # B-R2 replay projection (padded tokens / B-R1 forward throughput), forward scope


def fail(boundary, code, detail=""):
    V5.fail(boundary, code, detail)


def check_control(r: dict, chunk_doc: dict) -> list:
    """The frozen V5 control rules (check_row lines for the control part), unchanged."""
    q = r.get("qid")
    if set(r) != V5.ROW_KEYS:
        fail("rankings", "SCHEMA", f"{q} row keys")
    if r["status"] != "OK" or r["retrieval_mode"] != "dense":
        fail("rankings", "ROW_STATUS", q)
    if not V5.integer(r["union_chunk_depth"]) or r["union_chunk_depth"] != V5.DEPTH or not V5.integer(r["query_tokens_before_truncation"]):
        fail("rankings", "SCHEMA", f"{q} scalars")
    V5._latency(r["latency_ms"], f"{q} latency", True)
    V5._latency(r["control_latency_ms"], f"{q} control latency", False)
    c = r["chunk_top50"]
    if not isinstance(c, list) or len(c) != V5.DEPTH:
        fail("rankings", "CONTROL_DEPTH", q)
    for x in c:
        if not isinstance(x, dict) or set(x) != V5.CONTROL_KEYS or not isinstance(x["chunk_id"], str) or \
                not isinstance(x["document_id"], str) or not isinstance(x["cosine"], float) or not V5.num(x["cosine"]):
            fail("rankings", "SCHEMA", f"{q} control entry")
    ids = [x["chunk_id"] for x in c]
    if len(set(ids)) != V5.DEPTH:
        fail("rankings", "DUPLICATE_CANDIDATE", f"{q} control")
    for x in c:
        if x["chunk_id"] not in chunk_doc:
            fail("rankings", "CANDIDATE_NOT_IN_INDEX", q)
        if x["document_id"] != chunk_doc[x["chunk_id"]]:
            fail("rankings", "WRONG_DOCUMENT_MAPPING", q)
    for a, b in zip(c, c[1:]):
        if a["cosine"] < b["cosine"] or (a["cosine"] == b["cosine"] and a["chunk_id"] >= b["chunk_id"]):
            fail("rankings", "CONTROL_ORDER", q)
    if not isinstance(r["chunk_top10"], list) or V5.canonical(r["chunk_top10"]) != V5.canonical(c[:V5.FINAL]):
        fail("rankings", "CONTROL_TOP10", q)
    return ids


def check_treatment_depth(r: dict, ids: list, chunk_doc: dict, k: int = K) -> None:
    q = r["qid"]
    rr = r["rerank"]
    if not isinstance(rr, dict) or set(rr) != V5.RERANK_KEYS | {"candidate_depth"}:
        fail("rankings", "SCHEMA", f"{q} rerank keys")
    if rr["candidate_depth"] != k or rr["spec_sha256"] != V5.SPEC_SHA256 or not V5.integer(rr["pairs"]) or rr["pairs"] != k or \
            rr["membership_sha256"] != V5.membership_digest(ids[:k]):
        fail("rankings", "RERANK_BINDING", q)
    t = rr["chunk_top50"]
    if not isinstance(t, list) or len(t) != V5.DEPTH:
        fail("rankings", "TREATMENT_DEPTH", q)
    head, tail = t[:k], t[k:]
    pos = {cid: i + 1 for i, cid in enumerate(ids)}
    for x in head:
        if not isinstance(x, dict) or set(x) != V5.TREAT_KEYS or not isinstance(x["chunk_id"], str) or not isinstance(x["document_id"], str):
            fail("rankings", "SCHEMA", f"{q} reranked entry")
        if not isinstance(x["rerank_score"], float) or not V5.num(x["rerank_score"]):
            fail("rankings", "NON_FINITE_SCORE", q)
        if x["chunk_id"] not in pos or not V5.integer(x["dense_rank"]) or x["dense_rank"] != pos[x["chunk_id"]]:
            fail("rankings", "DENSE_RANK", q)
        if x["document_id"] != chunk_doc[x["chunk_id"]]:
            fail("rankings", "WRONG_DOCUMENT_MAPPING", f"{q} treatment")
    if sorted(x["dense_rank"] for x in head) != list(range(1, k + 1)):
        fail("rankings", "RERANKED_SET", q)  # exactly the first k dense candidates were reranked
    for a, b in zip(head, head[1:]):
        if (-a["rerank_score"], a["dense_rank"]) >= (-b["rerank_score"], b["dense_rank"]):
            fail("rankings", "TREATMENT_ORDER", q)
    for i, x in enumerate(tail):
        if not isinstance(x, dict) or set(x) != TAIL_KEYS:
            fail("rankings", "TAIL_SCHEMA", q)  # no score key on a candidate that was not reranked
        if x["chunk_id"] != ids[k + i] or x["dense_rank"] != k + i + 1 or x["document_id"] != chunk_doc[x["chunk_id"]]:
            fail("rankings", "TAIL_ORDER", q)
    if not isinstance(rr["chunk_top10"], list) or V5.canonical(rr["chunk_top10"]) != V5.canonical(t[:V5.FINAL]):
        fail("rankings", "TREATMENT_TOP10", q)
    if not V5.integer(rr["ties"]) or rr["ties"] != k - len({x["rerank_score"] for x in head}):
        fail("rankings", "TIES", q)
    if not V5.integer(rr["pairs_truncated"]) or not 0 <= rr["pairs_truncated"] <= k:
        fail("rankings", "SCHEMA", f"{q} truncation")
    tm = rr["timing"]
    if not isinstance(tm, dict) or set(tm) != V5.TIMING_KEYS or not all(V5.num(v) and v >= 0 for v in tm.values()) or \
            not V5.integer(tm["batches"]) or tm["batches"] != math.ceil(k / V5.BATCH):
        fail("rankings", "SCHEMA", f"{q} timing")


def gate(run: Path):
    up = V5.strict_object((run / "UPLOAD_RECEIPT.json").read_bytes(), "upload")
    for name in RP1E.FILES:
        if name not in up or RP1E.sha((run / name).read_bytes()) != up[name]["sha256"]:
            fail("publication", "FILE_DIGEST", name)
    proj, mem = RP1E.PROJECTION[0].read_bytes(), RP1E.MEMBERSHIP[0].read_bytes()
    if RP1E.sha(proj) != RP1E.PROJECTION[1] or RP1E.sha(mem) != RP1E.MEMBERSHIP[1]:
        fail("identity", "PROJECTION_OR_MEMBERSHIP_PIN")
    qids = {r["qid"] for r in V5.strict_jsonl(proj, "projection")}
    chunk_doc = V5.strict_object(mem, "membership")["chunks"]
    summary = V5.strict_object((run / "summary.json").read_bytes(), "summary")
    receipt = V5.strict_object((run / "run_receipt.json").read_bytes(), "receipt")
    probes = V5.strict_object((run / "scope_probes.json").read_bytes(), "probes")
    if summary.get("status") != "PASS" or summary.get("output_integrity") != "PASS" or probes.get("status") != "PASS":
        fail("summary", "STATUS")
    if receipt.get("status") != "COMPLETED" or receipt.get("queries") != 73 or receipt.get("qrel_in_runtime") is not False or \
            receipt.get("rerank_depth") != K or receipt.get("experiment") != "E041R-RP1-D30" or receipt.get("pairs") != 73 * K:
        fail("receipt", "STATUS")
    if (receipt.get("parent") or {}).get("index", {}).get("index_identity") != V5.OFFICIAL["parent_index_identity"]:
        fail("receipt", "PARENT")
    if receipt.get("runtime_query_fields") != ["qid", "question"]:
        fail("receipt", "QUERY_FIELDS")
    raw = V5.strict_jsonl((run / "rankings.jsonl").read_bytes(), "rankings")
    got = [r.get("qid") for r in raw]
    if len(got) != len(set(got)) or set(got) != qids:
        fail("rankings", "QID_SET")
    rows = {}
    for r in raw:
        ids = check_control(r, chunk_doc)
        check_treatment_depth(r, ids, chunk_doc)
        rows[r["qid"]] = r
    return rows, receipt, qids, {"summary": summary, "probes": probes}


def parity(d30: dict, b1: dict, replay30: dict) -> dict:
    dense_ids = dense_exact = 0
    cos_max = 0.0
    top50_same = top10_same = 0
    score_diffs, moved, rank_shift_max, missing = [], 0, 0, 0
    for q, r in d30.items():
        a, b = r["chunk_top50"], b1[q]["chunk_top50"]
        dense_ids += [x["chunk_id"] for x in a] == [x["chunk_id"] for x in b]
        dense_exact += V5.canonical(a) == V5.canonical(b)
        cos_max = max([cos_max] + [abs(x["cosine"] - y["cosine"]) for x, y in zip(a, b)])
        act = [x["chunk_id"] for x in r["rerank"]["chunk_top50"]]
        rep = [x["chunk_id"] for x in replay30[q]["rerank"]["chunk_top50"]]
        top50_same += act == rep
        top10_same += act[:10] == rep[:10]
        old = {x["chunk_id"]: x["rerank_score"] for x in b1[q]["rerank"]["chunk_top50"]}
        for x in r["rerank"]["chunk_top50"][:K]:
            if x["chunk_id"] in old:
                score_diffs.append(abs(x["rerank_score"] - old[x["chunk_id"]]))
            else:
                missing += 1
        rp = {cid: i for i, cid in enumerate(rep)}
        shifts = [abs(i - rp[cid]) if cid in rp else 50 for i, cid in enumerate(act)]
        moved += sum(s > 0 for s in shifts)
        rank_shift_max = max([rank_shift_max] + shifts)
    n = len(d30)
    return {"dense_top50": {"same_ids_and_order": dense_ids, "canonical_identical_incl_cosine": dense_exact, "of": n,
                            "max_abs_cosine_delta": cos_max},
            "r30_actual_vs_replay": {"top50_order_identical_queries": top50_same, "top10_identical_queries": top10_same, "of": n,
                                     "positions_moved": moved, "max_position_shift": rank_shift_max},
            "score_vs_b1_same_pair": {"pairs": len(score_diffs), "pairs_not_in_b1": missing,
                                      "max_abs": max(score_diffs) if score_diffs else None,
                                      "mean_abs": st.mean(score_diffs) if score_diffs else None,
                                      "exactly_equal": sum(d == 0.0 for d in score_diffs),
                                      "note": "same (question, chunk) pair scored in B-R1 (batch context of R50) and D30"}}


def evaluate(run: Path, b1_run: Path, qrel_loader=None) -> dict:
    rep = {"version": VERSION, "series": "GCP_RESEARCH_RP1", "experiment": "E041R-RP1-D30", "kind": "ACTUAL GCP EXECUTION",
           "dev_only": True, "evaluator_v5_sha256": RP1E.V5_SHA256}
    try:
        rows, receipt, qids, extra = gate(run)
        b1_rows, b1_receipt, _, _ = RP1E.gate(b1_run)
    except V5.IntegrityFailure as e:
        rep.update(status="INTEGRITY_FAILURE", boundary=e.boundary, code=e.code, detail=e.detail, qrel_loaded=False)
        return rep
    rep["integrity"] = {"status": "COMPLETE", "queries": len(rows), "reranked_per_query": K, "dense_tail_per_query": 50 - K,
                        "scope_probes": extra["probes"]["results"]}
    replay30 = REPLAY.depth_rows(b1_rows, K)
    rep["parity"] = parity(rows, b1_rows, replay30)
    if qrel_loader is None:
        import evaluate_exp_gcp as G

        def qrel_loader():
            return G.qrels()[0]
    grades = qrel_loader()
    rep["qrel_loaded"] = True
    per = V5.per_query(rows, grades, qids)
    rep["vs_dense_control"] = V5.compare(per, 73)
    r50_as_control = REPLAY.as_control(REPLAY.depth_rows(b1_rows, 50))
    per50 = V5.per_query({q: {**r50_as_control[q], "rerank": rows[q]["rerank"]} for q in qids}, grades, qids)
    rep["vs_R50"] = V5.compare(per50, 73)
    per_rep = V5.per_query(replay30, grades, qids)
    rep["replay_R30_vs_dense"] = V5.compare(per_rep, 73)
    e4m, e4q = V5.historical(*V5.E004M_RANKINGS), V5.historical(*V5.E004Q_RANKINGS)
    sets = V5.subsets(e4m, e4q, grades)
    perfect = sorted(q for q in qids if per[q]["control"]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"] >= 1 - 1e-12)
    rep["groups"] = {"ranking_failure_11": REPLAY.group(per, sets["ranking_failure_11"]),
                     "stage_a_15": REPLAY.group(per, sets["stage_a_15"]), "dense_perfect": REPLAY.group(per, perfect)}
    rep["diagnostics"] = V5.diagnostics(per, rows, grades)
    fwd_q = [r["rerank"]["timing"]["inference_ms"] / 1000 for r in rows.values()]
    rerank_stage = [r["latency_ms"]["rerank"] for r in rows.values()]
    rep["runtime"] = {
        "latency_total_ms": receipt["latency_total_ms"], "rerank_stage_ms": V5_stats(rerank_stage),
        "forward_s_per_query": {"mean": st.mean(fwd_q), "p50": st.median(fwd_q), "max": max(fwd_q)},
        "projected_forward_s_per_query": PROJECTED_FORWARD_S_PER_QUERY,
        "forward_actual_over_projection": st.mean(fwd_q) / PROJECTED_FORWARD_S_PER_QUERY,
        "padded_tokens": receipt["padded_tokens"], "padded_tokens_per_forward_second": receipt["padded_tokens_per_forward_second"],
        "rerank_forward_seconds": receipt["rerank_forward_seconds"], "query_loop_wall_seconds": receipt["query_loop_wall_seconds"],
        "pairs": receipt["pairs"], "pairs_truncated": receipt["pairs_truncated"], "memory": receipt["memory"],
        "embedder_load_seconds": receipt.get("embedder_load_seconds"),
        "b1_reference": {"forward_s_per_query": b1_receipt["rerank_forward_seconds"] / 73,
                         "padded_tokens_per_forward_second": b1_receipt["padded_tokens_per_forward_second"],
                         "latency_total_ms": b1_receipt["latency_total_ms"]}}
    rep["per_query_ndcg10"] = {q: {"control": per[q]["control"]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"],
                                   "r30": per[q]["treatment"]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"]}
                               for q in sorted(qids)}
    rep["status"] = "EVALUATED"
    return rep


def V5_stats(xs):
    xs = sorted(xs)
    return {"mean": st.mean(xs), "p50": st.median(xs), "p95": xs[min(len(xs) - 1, math.ceil(0.95 * len(xs)) - 1)], "max": xs[-1]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--b-r1", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    rep = evaluate(a.run, a.b_r1)
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "e041r_rp1_d30_evaluation.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str), "utf-8")
    print(json.dumps({"status": rep["status"], "code": rep.get("code"), "parity": rep.get("parity")}))
    return 0 if rep["status"] == "EVALUATED" else 2


if __name__ == "__main__":
    sys.exit(main())
