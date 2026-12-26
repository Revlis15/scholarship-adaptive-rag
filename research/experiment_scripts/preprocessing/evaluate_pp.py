"""SL26-RP1-PP-EVAL-V1: preprocessing Phase 1 (RP1-PP-P01/P02/P02P/P03/P06) vs the E004M dense control; P05-R replay.
Dev only, exploratory. Frozen (SHA-256 recorded) before any Phase 1 result exists.

Gates before the QREL:
  * control: the B-R1 dense control rankings (RP1 gate; = E004M@GCP vpzbb dense top-50, parity 73/73 in B-R1);
  * each arm: UPLOAD_RECEIPT digests, summary PASS (config, probes, staging, run, output integrity), receipt COMPLETED,
    config digest + experiment, truncated inputs = the offline count of the representation manifest, local chunk set has
    the configured digest, rows: 73 Dev qids, 50 unique chunks of the pinned set with their documents, finite
    non-increasing cosine with chunk_id tie order, top-10 prefix; query vectors equal the E004M@GCP query vectors.
Science (frozen V5 / e000_metrics functions, unchanged): Series A docs from top-10 chunks, Series B unique docs from top-50
chunks; V5.compare = paired bootstrap 10 000, Random(1103), percentile CI95.
Pre-registered additions (this file):
  * primary family (Holm, alpha 0.05): P02-P00, P02-P02P, P06-P00 on Series A nDCG@10. Two-sided bootstrap p-value from
    the SAME 10 000 resampled mean differences as the CI (Random(1103), k = n): p = min(1, 2 * min(#{b <= 0}, #{b >= 0}) / B).
    This is a percentile-bootstrap sign p-value (not a permutation test); reported with the CI, never alone.
  * document-clustered bootstrap (sensitivity): each query belongs to the cluster of its primary positive document = the
    positive document with the highest grade, ties -> smallest document_id; clusters resampled with replacement,
    Random(1103), 10 000; statistic = mean per-query difference over the resampled queries; percentile CI95.
  * sensitivity without V22G-005: queries for which V22G-005 has grade > 0 are removed; same paired bootstrap.
  * subgroups (DEV73_SUBGROUPS_V1, pre-registered) and failure sets: descriptive only (n, mean delta, up/down/same).
    Two failure definitions are kept apart: PP_E004M_RANK_GT5_OR_MISSING (preprocessing linkage, Series A first positive
    document rank > 5 or absent) and the Stage A/B sets ranking_failure_11 / stage_a_15 (V5.subsets).
  * P05-R (offline replay on the control rankings, reported separately): cross-document chunk pairs with cosine >= 0.98
    (secondary 0.95) computed from the E004M@GCP chunk vectors; walking the control top-50 in order, a chunk whose pair
    partner already occupies a slot joins that slot (all members and their documents are kept as provenance); the slot is
    represented by its first (highest-ranked) member's document; metrics are computed on the slot-lead document list with
    the same frozen functions. Merged members are classified as relevant / judged non-relevant / unjudged.
No equivalence is concluded from a CI containing 0. No generation-quality conclusion is drawn.
Usage: evaluate_pp.py --b-r1 DIR --runs DIR (subdirs P01 ...) --configs DIR --repr DIR --subgroups F --linkage F
       --e004m DIR --out NEW_DIR
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from random import Random
from statistics import mean

HERE = Path(__file__).resolve().parent
RP_SCRIPTS = HERE.parent.parent / "scripts"
sys.path.insert(0, str(RP_SCRIPTS))
import evaluate_research_rp1 as RP1E  # noqa: E402
import evaluate_br5_tok512 as BR5E  # noqa: E402

V5 = RP1E.V5
VERSION = "SL26-RP1-PP-EVAL-V1"
ARMS = ("P01", "P02", "P02P", "P03", "P06")
PRIMARY_FAMILY = (("P02", "P00"), ("P02", "P02P"), ("P06", "P00"))
SECONDARY = (("P01", "P00"), ("P03", "P00"), ("P02P", "P00"))
ND = ("docs_from_top10_chunks", "doc_ndcg_linear_at_10")
B, SEED, ALPHA = 10_000, 1103, 0.05


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def jsonl(p: Path) -> list:
    return [json.loads(x) for x in p.read_text("utf-8").split("\n") if x.strip()]


def gate_arm(arm: str, run: Path, cfg_path: Path, chunks_path: Path, qids: set, expected_trunc: int):
    up = json.loads((run / "UPLOAD_RECEIPT.json").read_bytes())
    for name, v in up.items():
        if sha((run / name).read_bytes()) != v["sha256"]:
            V5.fail(arm, "FILE_DIGEST", name)
    s = json.loads((run / "summary.json").read_bytes())
    if s["status"] != "PASS" or s.get("output_integrity") != "PASS" or any(v not in ("PASS", "COMPLETED") for v in s["steps"].values()):
        V5.fail(arm, "SUMMARY")
    cfg_raw = cfg_path.read_bytes()
    cfg = json.loads(cfg_raw)
    if s["config"]["sha256"] != sha(cfg_raw) or cfg["experiment"] != f"RP1-PP-{arm}":
        V5.fail(arm, "CONFIG")
    if json.loads((run / "scope_probes.json").read_bytes())["status"] != "PASS":
        V5.fail(arm, "PROBES")
    rec = json.loads((run / "run_receipt.json").read_bytes())
    if rec["status"] != "COMPLETED" or rec["embedding"]["truncated_inputs"] != expected_trunc or \
            rec["embedding"].get("inputs_over_max_seq_length") != expected_trunc or rec["qrel_in_runtime"] is not False or \
            rec["chunk_set"]["chunk_ids_sha256"] != cfg["expect"]["chunk_ids_sha256"]:
        V5.fail(arm, "RECEIPT")
    if sha(chunks_path.read_bytes()) != cfg["expect"]["chunks_jsonl_sha256"]:
        V5.fail(arm, "CHUNK_SET_DIGEST")
    chunk_doc = {r["chunk_id"]: r["document_id"] for r in jsonl(chunks_path)}
    rows = {}
    for r in jsonl(run / "rankings.jsonl"):
        q = r["qid"]
        c = r["chunk_top50"]
        ids, sc = [x["chunk_id"] for x in c], [x["cosine"] for x in c]
        if q in rows or r["status"] != "OK" or len(ids) != 50 or len(set(ids)) != 50 or r["chunk_top10"] != c[:10] or "rerank" in r:
            V5.fail(arm, "ROW", q)
        if any(chunk_doc.get(x["chunk_id"]) != x["document_id"] for x in c):
            V5.fail(arm, "MEMBERSHIP", q)
        if not all(isinstance(v, float) and math.isfinite(v) for v in sc) or \
                any(sc[i] < sc[i + 1] or (sc[i] == sc[i + 1] and ids[i] > ids[i + 1]) for i in range(49)):
            V5.fail(arm, "ORDER", q)
        rows[q] = r
    if set(rows) != qids:
        V5.fail(arm, "QID_SET")
    return rows, rec, cfg, s


def boot_p(diffs: list) -> dict:
    """Same resampling stream as wave1.paired (Random(1103), 10 000 x choices(k=n)); two-sided sign p-value + CI."""
    rng = Random(SEED)
    boot = sorted(mean(rng.choices(diffs, k=len(diffs))) for _ in range(B))
    le, ge = sum(b <= 0 for b in boot), sum(b >= 0 for b in boot)
    return {"mean": mean(diffs), "ci95": [boot[249], boot[9749]], "p_two_sided": min(1.0, 2 * min(le, ge) / B), "n": len(diffs)}


def cluster_boot(diffs: dict, cluster_of: dict) -> dict:
    clusters = {}
    for q, d in diffs.items():
        clusters.setdefault(cluster_of[q], []).append(d)
    keys = sorted(clusters)
    rng = Random(SEED)
    boot = []
    for _ in range(B):
        pick = rng.choices(keys, k=len(keys))
        vals = [d for k in pick for d in clusters[k]]
        boot.append(mean(vals))
    boot.sort()
    return {"mean": mean(diffs.values()), "ci95": [boot[249], boot[9749]], "clusters": len(keys), "n": len(diffs),
            "largest_cluster": max(len(v) for v in clusters.values())}


def holm(ps: dict) -> dict:
    order = sorted(ps, key=lambda k: ps[k])
    out, run = {}, 0.0
    m = len(order)
    for i, k in enumerate(order):
        run = max(run, min(1.0, (m - i) * ps[k]))
        out[k] = {"p": ps[k], "p_holm": run, "reject_at_0_05": run < ALPHA}
    return out


def first_pos_rank(docs: list, grades: dict):
    for i, d in enumerate(list(dict.fromkeys(docs))[:10], start=1):
        if grades.get(d, 0) > 0:
            return i
    return None


def judged_class(doc: str, grades: dict) -> str:
    return "relevant" if grades.get(doc, 0) > 0 else ("judged_non_relevant" if doc in grades else "unjudged")


def near_dup_pairs(vectors: dict, chunk_doc: dict, thr: float) -> set:
    import numpy as np
    ids = sorted(vectors)
    M = np.array([vectors[i] for i in ids], dtype=np.float64)
    M /= np.linalg.norm(M, axis=1, keepdims=True)
    S = M @ M.T
    out = set()
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            if S[i, j] >= thr and chunk_doc[ids[i]] != chunk_doc[ids[j]]:
                out.add(frozenset((ids[i], ids[j])))
    return out


def collapse(top50: list, pairs: set):
    slots = []
    where = {}
    for x in top50:
        cid = x["chunk_id"]
        hit = next((where[o] for o in where if frozenset((cid, o)) in pairs), None)
        if hit is None:
            where[cid] = len(slots)
            slots.append([x])
        else:
            where[cid] = hit
            slots[hit].append(x)
    return slots


def main() -> int:
    ap = argparse.ArgumentParser()
    for k in ("b-r1", "runs", "configs", "repr", "subgroups", "linkage", "e004m", "out"):
        ap.add_argument(f"--{k}", type=Path, required=True)
    a = ap.parse_args()
    b1, _, qids, _ = RP1E.gate(a.b_r1)
    man = json.loads((a.repr / "REPRESENTATIONS_MANIFEST.json").read_bytes())
    arms, recs, sums = {}, {}, {}
    for arm in ARMS:
        arms[arm], recs[arm], _, sums[arm] = gate_arm(arm, a.runs / arm, a.configs / f"RP1-PP-{arm}.config.json",
                                                      a.repr / f"{arm}.chunks.jsonl", qids, man["arms"][arm]["truncated_gt_512"])
    # query-encoding parity vs E004M@GCP (same model, same query text)
    up = json.loads((a.e004m / "UPLOAD_RECEIPT.json").read_bytes())
    for name in ("chunk_vectors.jsonl", "query_vectors.jsonl", "rankings.jsonl"):
        if sha((a.e004m / name).read_bytes()) != up[name]["sha256"]:
            V5.fail("e004m", "FILE_DIGEST", name)
    qv_c = {r["qid"]: r["embedding"] for r in jsonl(a.e004m / "query_vectors.jsonl")}
    qpar = {}
    for arm in ARMS:
        qv_t = {r["qid"]: r["embedding"] for r in jsonl(a.runs / arm / "query_vectors.jsonl")}
        qpar[arm] = max(abs(x - y) for q in qids for x, y in zip(qv_t[q], qv_c[q]))
    # ---------------- science (QREL only after every gate)
    import evaluate_exp_gcp as G
    grades = G.qrels()[0]
    Q = sorted(qids)
    docs = {"P00": {q: [x["document_id"] for x in b1[q]["chunk_top50"]] for q in Q}}
    for arm in ARMS:
        docs[arm] = {q: [x["document_id"] for x in arms[arm][q]["chunk_top50"]] for q in Q}
    ev = {k: {q: V5.evaluate(v[q], grades[q]) for q in Q} for k, v in docs.items()}

    def cmp(t, c):
        return V5.compare({q: {"control": ev[c][q], "treatment": ev[t][q]} for q in Q}, len(Q))

    def nd(k, q):
        return ev[k][q][ND[0]]["metrics"][ND[1]]

    def means(k):
        return {s: {m: (lambda v: sum(v) / len(v) if v else None)([ev[k][q][s]["metrics"][m] for q in Q if ev[k][q][s]["metrics"][m] is not None])
                    for m in V5.METRICS} for s in V5.SERIES}

    def diag(k):
        out = {}
        for s in V5.SERIES:
            out[s] = {"unique_document_depth": sum(ev[k][q][s]["unique_depth"] for q in Q) / len(Q),
                      "duplicate_share": sum(ev[k][q][s]["duplicate_rate"] for q in Q) / len(Q),
                      "unjudged_chunk_share": sum(ev[k][q][s]["unjudged_chunks"] for q in Q) / sum(ev[k][q][s]["chunk_count"] for q in Q)}
        out["candidate_coverage_at_50"] = sum(BR5E.coverage(docs[k][q], grades[q]) for q in Q) / len(Q)
        return out

    comparisons = {f"{t}-{c}": cmp(t, c) for t, c in PRIMARY_FAMILY + SECONDARY}
    diffs = {f"{t}-{c}": {q: nd(t, q) - nd(c, q) for q in Q} for t, c in PRIMARY_FAMILY + SECONDARY}
    prim = {k: boot_p([diffs[k][q] for q in Q]) for k in (f"{t}-{c}" for t, c in PRIMARY_FAMILY)}
    # cross-check: the CI of boot_p equals the frozen V5/wave1 CI for the same contrast
    for k in prim:
        assert prim[k]["ci95"] == comparisons[k][ND[0]][ND[1]]["paired_bootstrap_95"], k
    holm_res = holm({k: v["p_two_sided"] for k, v in prim.items()})
    sec_p = {k: boot_p([diffs[k][q] for q in Q]) for k in (f"{t}-{c}" for t, c in SECONDARY)}
    # sensitivity
    cluster_of = {}
    for q in Q:
        pos = sorted(((-g, d) for d, g in grades[q].items() if g > 0))
        cluster_of[q] = pos[0][1] if pos else f"_noqrel_{q}"
    without = [q for q in Q if grades[q].get("V22G-005", 0) <= 0]
    sens = {k: {"document_clustered_bootstrap": cluster_boot(diffs[k], cluster_of),
                "without_V22G-005": boot_p([diffs[k][q] for q in without])} for k in diffs}
    # subgroups and failure sets (descriptive)
    sg = json.loads(a.subgroups.read_bytes())
    link = json.loads(a.linkage.read_bytes())
    e4m, e4q = V5.historical(*V5.E004M_RANKINGS), V5.historical(*V5.E004Q_RANKINGS)
    stage_b = V5.subsets(e4m, e4q, grades)
    pp_fail = sorted(q for q in Q if (first_pos_rank(docs["P00"][q], grades[q]) or 99) > 5)
    groups = {**{k: v for k, v in sg["subgroups"].items()},
              **{f"e004m_failure:{k}": v for k, v in sg["e004m_failure_sets"].items()},
              "PP_E004M_RANK_GT5_OR_MISSING": pp_fail,
              "STAGE_B:ranking_failure_11": stage_b["ranking_failure_11"], "STAGE_B:stage_a_15": stage_b["stage_a_15"],
              "positive_includes_V22G-005": sorted(set(Q) - set(without))}

    def desc(k, qs):
        d = [diffs[k][q] for q in qs]
        return {"n": len(qs), "mean_delta_ndcg10_A": sum(d) / len(d) if d else None, "improved": sum(x > 1e-14 for x in d),
                "declined": sum(x < -1e-14 for x in d), "unchanged": sum(abs(x) <= 1e-14 for x in d)}
    subgroup_rep = {g: {k: desc(k, qs) for k in diffs} for g, qs in groups.items()}
    failure_defs = {"PP_E004M_RANK_GT5_OR_MISSING": {"n": len(pp_fail), "equals_linkage_file": pp_fail == sorted(link["failing_queries_series_a"])},
                    "STAGE_B:ranking_failure_11": {"n": len(stage_b["ranking_failure_11"])},
                    "overlap_pp_vs_ranking_failure_11": len(set(pp_fail) & set(stage_b["ranking_failure_11"])),
                    "overlap_pp_vs_stage_a_15": len(set(pp_fail) & set(stage_b["stage_a_15"])),
                    "definitions": {"PP_E004M_RANK_GT5_OR_MISSING": "control Series A: first positive document rank > 5 or no positive in the top-10 chunk documents",
                                    "ranking_failure_11": "V5.subsets: E004M and E004Q both Recall@5 < 1 and every positive document inside E004M top-50 chunks",
                                    "stage_a_15": "V5.subsets: E004M and E004Q both Recall@5 < 1"}}
    fail_ranks = {q: {k: first_pos_rank(docs[k][q], grades[q]) for k in docs} for q in pp_fail}
    per_query = {k: {"improved": sorted(q for q in Q if diffs[k][q] > 1e-14), "declined": sorted(q for q in Q if diffs[k][q] < -1e-14)}
                 for k in diffs}
    # ---------------- P05-R
    cv = {r["chunk_id"]: r["embedding"] for r in jsonl(a.e004m / "chunk_vectors.jsonl")}
    control_chunk_doc = {x["chunk_id"]: x["document_id"] for q in Q for x in b1[q]["chunk_top50"]}
    for r in jsonl(a.e004m / "rankings.jsonl"):
        for x in r["chunk_top50"]:
            control_chunk_doc[x["chunk_id"]] = x["document_id"]
    if not set(control_chunk_doc) <= set(cv):
        V5.fail("p05r", "VECTOR_MEMBERSHIP")
    doc_of = {}
    e4_rows = jsonl(a.e004m / "rankings.jsonl")
    for r in e4_rows:
        for x in r["chunk_top50"]:
            doc_of[x["chunk_id"]] = x["document_id"]
    if len(cv) != 438:
        V5.fail("p05r", "VECTOR_COUNT", str(len(cv)))
    p05 = {}
    all_doc = {**doc_of, **control_chunk_doc}
    missing = [c for c in cv if c not in all_doc]
    for thr in (0.98, 0.95):
        pairs = near_dup_pairs({c: v for c, v in cv.items() if c in all_doc}, all_doc, thr)
        ev_r, merged = {}, {"relevant": 0, "judged_non_relevant": 0, "unjudged": 0}
        prov = {}
        for q in Q:
            slots = collapse(b1[q]["chunk_top50"], pairs)
            lead = [s[0]["document_id"] for s in slots]
            ev_r[q] = V5.evaluate(lead, grades[q])
            prov[q] = [[{"chunk_id": m["chunk_id"], "document_id": m["document_id"]} for m in s] for s in slots if len(s) > 1]
            for s in slots[:10]:
                for m in s[1:]:
                    merged[judged_class(m["document_id"], grades[q])] += 1
        res = V5.compare({q: {"control": ev["P00"][q], "treatment": ev_r[q]} for q in Q}, len(Q))
        p05[str(thr)] = {"pairs": len(pairs), "documents_involved": len({all_doc[c] for p in pairs for c in p}),
                         "vs_control": res, "merged_members_in_top10_slots_by_judgment": merged,
                         "queries_with_merge_in_top10": sum(1 for q in Q if any(len(s) > 1 for s in collapse(b1[q]["chunk_top50"], pairs)[:10])),
                         "slot_metric_rule": "slot = lead (highest-ranked) member's document; members kept as provenance",
                         "provenance_merged_slots": prov}
    # semantic-dup co-occurrence in control top-10 by judgment (review item 8)
    pairs95 = near_dup_pairs({c: v for c, v in cv.items() if c in all_doc}, all_doc, 0.95)
    cooc = {"slots": 0, "both_relevant": 0, "one_relevant": 0, "no_relevant_both_judged": 0, "no_relevant_any_unjudged": 0}
    for q in Q:
        top = [x["chunk_id"] for x in b1[q]["chunk_top10"]]
        for i in range(10):
            for j in range(i + 1, 10):
                if frozenset((top[i], top[j])) in pairs95:
                    cl = [judged_class(all_doc[top[i]], grades[q]), judged_class(all_doc[top[j]], grades[q])]
                    cooc["slots"] += 1
                    nrel = cl.count("relevant")
                    key = "both_relevant" if nrel == 2 else "one_relevant" if nrel == 1 else (
                        "no_relevant_any_unjudged" if "unjudged" in cl else "no_relevant_both_judged")
                    cooc[key] += 1
    # ---------------- runtime / representation stats
    runtime = {arm: {"embedding": {k: recs[arm]["embedding"].get(k) for k in ("chunks", "wall_seconds", "process_cpu_seconds", "total_input_tokens",
                                                                             "padded_tokens_batch4", "truncated_inputs", "inputs_over_max_seq_length")},
                     "embedder_load_seconds": recs[arm]["embedder_load_seconds"], "index": recs[arm]["index"],
                     "index_vector_bytes_fp32": recs[arm]["embedding"]["chunks"] * 1024 * 4,
                     "latency_total_ms": recs[arm]["latency_total_ms"], "memory": recs[arm]["memory"],
                     "execution": sums[arm].get("execution"), "summary_wall_seconds": sums[arm].get("wall_seconds"),
                     "host": {k: recs[arm]["host_profile"].get(k) for k in ("cpu_model", "logical_cpus", "threads")}} for arm in ARMS}
    rep = {"version": VERSION, "dev_only": True, "exploratory": True,
           "gates": {"control": "B-R1 dense control (RP1 gate PASS)", "arms": "PASS", "query_encoding_max_abs_delta_vs_E004M": qpar,
                     "p05r_vectors_without_document": len(missing)},
           "means": {k: means(k) for k in docs}, "comparisons": comparisons,
           "primary_family": {"contrasts": prim, "holm": holm_res, "alpha": ALPHA,
                              "p_value_method": "two-sided percentile-bootstrap sign p = min(1, 2*min(#b<=0, #b>=0)/10000), same Random(1103) stream as the CI"},
           "secondary_p_unadjusted": sec_p, "sensitivity": sens, "cluster_rule": "primary positive document (highest grade, ties -> smallest id)",
           "clusters": len(set(cluster_of.values())),
           "diagnostics": {k: diag(k) for k in docs}, "subgroups_descriptive": subgroup_rep, "failure_definitions": failure_defs,
           "failure_first_positive_rank_A": fail_ranks, "per_query_primary_metric": per_query,
           "per_query_ndcg10_A": {q: {k: nd(k, q) for k in docs} for q in Q},
           "p05r_offline_replay": p05, "semantic_dup_cooccurrence_control_top10_ge_0_95": cooc,
           "representation_stats": {k: man["arms"][k] for k in man["arms"]}, "runtime": runtime}
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "pp_phase1_evaluation.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str), "utf-8")
    M = V5.METRICS
    for k in docs:
        A_, B_ = rep["means"][k]["docs_from_top10_chunks"], rep["means"][k]["unique_docs_from_top50_chunks"]
        print(f"{k:5s} A " + " ".join(f"{m[4:8]} {A_[m]:.4f}" for m in M) + " | B " + " ".join(f"{m[4:8]} {B_[m]:.4f}" for m in M))
    for k, v in prim.items():
        print(f"PRIMARY {k}: {v['mean']:+.4f} CI[{v['ci95'][0]:+.4f},{v['ci95'][1]:+.4f}] p={v['p_two_sided']:.4f} holm={holm_res[k]['p_holm']:.4f}")
    for k, v in sec_p.items():
        print(f"SECOND  {k}: {v['mean']:+.4f} CI[{v['ci95'][0]:+.4f},{v['ci95'][1]:+.4f}] p={v['p_two_sided']:.4f}")
    for thr, v in p05.items():
        c = v["vs_control"][ND[0]][ND[1]]
        print(f"P05-R {thr}: pairs {v['pairs']} {c['absolute']:+.4f} CI{c['paired_bootstrap_95']} merged {v['merged_members_in_top10_slots_by_judgment']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
