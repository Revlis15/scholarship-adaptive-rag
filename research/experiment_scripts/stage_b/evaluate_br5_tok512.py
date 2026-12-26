"""SL26-RP1-BR5-EVAL-V1: B-R5 token-aware chunking (E041R-RP1-TOK512) vs the E004M dense control. Dev only, exploratory.

Gates before the QREL:
  * control: the B-R1 dense control rankings (RP1 gate; = E004M@GCP vpzbb dense top-50, parity 73/73 in B-R1);
  * treatment: UPLOAD_RECEIPT digests, summary PASS (config, probes, staging, run, output integrity), receipt COMPLETED with
    the pinned config digest, 0 truncated inputs; the local chunk set has the configured digest; every treatment row: 73
    Dev qids, 50 unique chunks of the pinned set with their documents, finite non-increasing cosine, chunk_id tie order,
    top-10 prefix; query vectors vs the E004M@GCP query vectors (same model, same text).
Science (frozen V5 functions, unchanged): evaluate (Series A docs from top-10 chunks, Series B unique docs from top-50 chunks),
compare = paired bootstrap 10 000 / Random(1103), subsets (Stage A groups). Secondary: E021O@GCP (fixed 1200/150).
Usage: evaluate_br5_tok512.py --run <downloaded run dir> --b-r1 <B-R1 main dir> --chunks <chunks.jsonl> --config <config>
       --e021o <E021O run dir> --e004m <E004M run dir> --out <new dir>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate_research_rp1 as RP1E  # noqa: E402

V5 = RP1E.V5
VERSION = "SL26-RP1-BR5-EVAL-V1"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def jsonl(p: Path) -> list:
    return [json.loads(x) for x in p.read_text("utf-8").split("\n") if x.strip()]


def gate_treatment(run: Path, cfg_path: Path, chunks_path: Path, qids: set) -> tuple[dict, dict, dict]:
    up = json.loads((run / "UPLOAD_RECEIPT.json").read_bytes())
    for name, v in up.items():
        if sha((run / name).read_bytes()) != v["sha256"]:
            V5.fail("treatment", "FILE_DIGEST", name)
    s = json.loads((run / "summary.json").read_bytes())
    if s["status"] != "PASS" or s.get("output_integrity") != "PASS" or \
            any(v not in ("PASS", "COMPLETED") for v in s["steps"].values()):
        V5.fail("treatment", "SUMMARY")
    cfg_raw = cfg_path.read_bytes()
    cfg = json.loads(cfg_raw)
    if s["config"]["sha256"] != sha(cfg_raw) or cfg["experiment"] != "E041R-RP1-TOK512":
        V5.fail("treatment", "CONFIG")
    if json.loads((run / "scope_probes.json").read_bytes())["status"] != "PASS":
        V5.fail("treatment", "PROBES")
    rec = json.loads((run / "run_receipt.json").read_bytes())
    if rec["status"] != "COMPLETED" or rec["embedding"]["truncated_inputs"] != 0 or rec["qrel_in_runtime"] is not False or \
            rec["chunk_set"]["chunk_ids_sha256"] != cfg["expect"]["chunk_ids_sha256"]:
        V5.fail("treatment", "RECEIPT")
    if sha(chunks_path.read_bytes()) != cfg["expect"]["chunks_jsonl_sha256"]:
        V5.fail("treatment", "CHUNK_SET_DIGEST")
    chunk_doc = {r["chunk_id"]: r["document_id"] for r in jsonl(chunks_path)}
    rows = {}
    for r in jsonl(run / "rankings.jsonl"):
        q = r["qid"]
        if q in rows:
            V5.fail("treatment", "DUPLICATE_QID")
        c = r["chunk_top50"]
        ids, s_ = [x["chunk_id"] for x in c], [x["cosine"] for x in c]
        if r["status"] != "OK" or len(ids) != 50 or len(set(ids)) != 50 or r["chunk_top10"] != c[:10] or "rerank" in r:
            V5.fail("treatment", "ROW", q)
        if any(chunk_doc.get(x["chunk_id"]) != x["document_id"] for x in c):
            V5.fail("treatment", "MEMBERSHIP", q)
        if not all(isinstance(v, float) and math.isfinite(v) for v in s_) or \
                any(s_[i] < s_[i + 1] or (s_[i] == s_[i + 1] and ids[i] > ids[i + 1]) for i in range(49)):
            V5.fail("treatment", "ORDER", q)
        rows[q] = r
    if set(rows) != qids:
        V5.fail("treatment", "QID_SET")
    return rows, rec, cfg


def coverage(docs50: list, grades: dict) -> float:
    pos = {d for d, g in grades.items() if g > 0}
    return len(pos & set(docs50)) / len(pos)


def first_rel(docs: list, grades: dict):
    for i, d in enumerate(docs, start=1):
        if grades.get(d, 0) > 0:
            return i
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    for k in ("run", "b-r1", "chunks", "config", "e021o", "e004m", "out"):
        ap.add_argument(f"--{k}", type=Path, required=True)
    a = ap.parse_args()
    b1, _, qids, _ = RP1E.gate(a.b_r1)
    tr, rec, cfg = gate_treatment(a.run, a.config, a.chunks, qids)
    # E021O (secondary): official Stage A rankings, digests from its upload receipt
    up = json.loads((a.e021o / "UPLOAD_RECEIPT.json").read_bytes())
    if sha((a.e021o / "rankings.jsonl").read_bytes()) != up["rankings.jsonl"]["sha256"]:
        V5.fail("e021o", "FILE_DIGEST")
    e21 = {r["qid"]: r for r in jsonl(a.e021o / "rankings.jsonl")}
    if set(e21) != qids:
        V5.fail("e021o", "QID_SET")
    # query-encoding parity: treatment query vectors vs E004M@GCP query vectors (same model, same query text)
    qv_t = {r["qid"]: r["embedding"] for r in jsonl(a.run / "query_vectors.jsonl")}
    qv_c = {r["qid"]: r["embedding"] for r in jsonl(a.e004m / "query_vectors.jsonl")}
    qpar = {"queries": len(qv_t), "max_abs_component_delta": max(abs(x - y) for q in qids for x, y in zip(qv_t[q], qv_c[q])),
            "min_cosine": min(sum(x * y for x, y in zip(qv_t[q], qv_c[q])) for q in qids)}
    # ---------------- science (QREL after every gate)
    import evaluate_exp_gcp as G
    grades = G.qrels()[0]
    Q = sorted(qids)
    docs = {"control": {q: [x["document_id"] for x in b1[q]["chunk_top50"]] for q in Q},
            "tok512": {q: [x["document_id"] for x in tr[q]["chunk_top50"]] for q in Q},
            "e021o": {q: [x["document_id"] for x in e21[q]["chunk_top50"]] for q in Q}}
    ev = {k: {q: V5.evaluate(v[q], grades[q]) for q in Q} for k, v in docs.items()}

    def cmp(t, c):
        return V5.compare({q: {"control": ev[c][q], "treatment": ev[t][q]} for q in Q}, len(Q))

    def means(k):
        return {s: {m: sum(ev[k][q][s]["metrics"][m] for q in Q) / len(Q) for m in V5.METRICS} for s in V5.SERIES}

    def diag(k):
        out = {}
        for s in V5.SERIES:
            out[s] = {"unique_document_depth": sum(ev[k][q][s]["unique_depth"] for q in Q) / len(Q),
                      "duplicate_share": sum(ev[k][q][s]["duplicate_rate"] for q in Q) / len(Q),
                      "unjudged_chunk_share": sum(ev[k][q][s]["unjudged_chunks"] for q in Q) /
                      sum(ev[k][q][s]["chunk_count"] for q in Q)}
        out["candidate_coverage_at_50"] = sum(coverage(docs[k][q], grades[q]) for q in Q) / len(Q)
        return out

    nd = lambda k, q: ev[k][q]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"]  # noqa: E731
    e4m, e4q = V5.historical(*V5.E004M_RANKINGS), V5.historical(*V5.E004Q_RANKINGS)
    sets = V5.subsets(e4m, e4q, grades)
    perfect = sorted(q for q in Q if nd("control", q) >= 1 - 1e-12)
    groups = {}
    for gname, gq in (("ranking_failure_11", sets["ranking_failure_11"]), ("stage_a_15", sets["stage_a_15"]),
                      ("dense_perfect", perfect)):
        d = [nd("tok512", q) - nd("control", q) for q in gq]
        groups[gname] = {"n": len(gq), "mean_delta_ndcg10_A": sum(d) / len(d) if d else None,
                         "improved": sum(x > 1e-14 for x in d), "declined": sum(x < -1e-14 for x in d),
                         "unchanged": sum(abs(x) <= 1e-14 for x in d)}
    # granularity: coverage@50 and Series A unique depth per query, first relevant document rank in top-10 chunk docs
    gran = {"coverage50": {"gain": 0, "loss": 0, "same": 0}, "first_relevant_rank_A": {"better": 0, "worse": 0, "same": 0,
                                                                                         "control_none": 0, "tok512_none": 0},
            "unique_docs_top10_chunks": {"more": 0, "fewer": 0, "same": 0}}
    for q in Q:
        c0, c1 = coverage(docs["control"][q], grades[q]), coverage(docs["tok512"][q], grades[q])
        gran["coverage50"]["gain" if c1 > c0 + 1e-12 else "loss" if c1 < c0 - 1e-12 else "same"] += 1
        f0 = first_rel(list(dict.fromkeys(docs["control"][q][:10])), grades[q])
        f1 = first_rel(list(dict.fromkeys(docs["tok512"][q][:10])), grades[q])
        if f0 is None:
            gran["first_relevant_rank_A"]["control_none"] += 1
        if f1 is None:
            gran["first_relevant_rank_A"]["tok512_none"] += 1
        if f0 is not None and f1 is not None:
            gran["first_relevant_rank_A"]["better" if f1 < f0 else "worse" if f1 > f0 else "same"] += 1
        u0, u1 = len(set(docs["control"][q][:10])), len(set(docs["tok512"][q][:10]))
        gran["unique_docs_top10_chunks"]["more" if u1 > u0 else "fewer" if u1 < u0 else "same"] += 1
    vs_c = cmp("tok512", "control")
    prim = vs_c["docs_from_top10_chunks"]["doc_ndcg_linear_at_10"]["paired_bootstrap_95"]
    lat_t = rec["latency_total_ms"]
    lat_c = [b1[q]["control_latency_ms"]["total"] for q in Q]
    rep = {"version": VERSION, "dev_only": True, "exploratory": True,
           "treatment": {"experiment": "E041R-RP1-TOK512", "execution": json.loads((a.run / "summary.json").read_bytes())["execution"],
                         "config_sha256": sha(a.config.read_bytes()), "chunks": cfg["expect"]["chunks"]},
           "gates": {"control": "B-R1 dense control (RP1 gate PASS)", "treatment": "PASS", "e021o": "PASS",
                     "query_encoding_parity_vs_E004M": qpar},
           "means": {k: means(k) for k in ("control", "tok512", "e021o")},
           "vs_control": vs_c, "vs_e021o_secondary": cmp("tok512", "e021o"), "e021o_vs_control_reference": cmp("e021o", "control"),
           "diagnostics": {k: diag(k) for k in ("control", "tok512", "e021o")}, "groups_vs_control": groups,
           "granularity": gran,
           "doc19_stop_rule": {"primary_ci95": prim, "entirely_below_zero": prim[1] < 0,
                               "decision": "EXCLUDE from combination candidates" if prim[1] < 0 else
                               ("INCONCLUSIVE (CI contains 0)" if prim[0] <= 0 <= prim[1] else "CI entirely above 0")},
           "runtime": {"embedding": rec["embedding"], "embedder_load_seconds": rec["embedder_load_seconds"],
                       "index": rec["index"], "query_latency_ms_tok512": lat_t,
                       "query_latency_ms_control_b1_run": {"mean": sum(lat_c) / len(lat_c),
                                                           "p50": sorted(lat_c)[len(lat_c) // 2]},
                       "memory": rec["memory"], "host": {k: rec["host_profile"].get(k) for k in ("cpu_model", "logical_cpus", "threads")}},
           "per_query_ndcg10_A": {q: {"control": nd("control", q), "tok512": nd("tok512", q)} for q in Q}}
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "br5_tok512_evaluation.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str), "utf-8")
    M = V5.METRICS
    for k in ("control", "tok512", "e021o"):
        A, B = rep["means"][k]["docs_from_top10_chunks"], rep["means"][k]["unique_docs_from_top50_chunks"]
        print(f"{k:8s} A " + " ".join(f"{m[4:8]} {A[m]:.4f}" for m in M) + " | B " + " ".join(f"{m[4:8]} {B[m]:.4f}" for m in M))
    for name, c in (("tok-ctl", vs_c), ("tok-e21o", rep["vs_e021o_secondary"]), ("e21o-ctl", rep["e021o_vs_control_reference"])):
        for s in V5.SERIES:
            print(f"{name} {s[:6]} " + " ".join(
                f"{m[4:8]} {c[s][m]['absolute']:+.4f}[{c[s][m]['paired_bootstrap_95'][0]:+.3f},{c[s][m]['paired_bootstrap_95'][1]:+.3f}]"
                f"{c[s][m]['improved']}/{c[s][m]['declined']}/{c[s][m]['unchanged']}" for m in M))
    print(json.dumps({"diag": rep["diagnostics"], "groups": groups, "gran": gran, "stop": rep["doc19_stop_rule"], "qpar": qpar},
                     default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
