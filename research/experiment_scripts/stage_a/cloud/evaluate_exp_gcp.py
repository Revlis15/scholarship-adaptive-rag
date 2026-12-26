"""Generalized Stage A evaluator SL26-GEN-EVAL-V1 (local only; QREL never leaves this machine or enters a runtime).

Built on the frozen pieces, imported verbatim, never re-implemented:
  * e000_metrics (protocol SL26_DOC_E000_V1: SERIES, METRICS, evaluate, aggregate);
  * evaluate_e000_gcp (Tolerance B1-V2: TOLERANCE, identity_compare, ranking_compare, vector_compare, per_query, series_shares,
    the checksum-pinned QREL projection and the 105 Extended members);
  * wave1 (paired percentile bootstrap, 10000 resamples, seed 1103; the E003D selector `diverse`);
  * wave2_completion/summarize.paths (the historical LOCAL_CPU run directories).

Three separate kinds of checks, reported separately and never mixed:
  A  INTEGRITY: the GCP run is the approved transformation (signed payload, pipeline, image, sealed index, parent identity
     and reuse, retrieval mechanism recomputed from the run's own evidence).
  B  REPLICATION: GCP_RESEARCH vs the corresponding historical LOCAL_CPU run (Tolerance B1-V2 + the frozen mode rules below).
  C  SCIENCE: treatment vs E000@GCP (metrics, per-query deltas, paired bootstrap, coverage, depth, duplicates, unjudged,
     latency, build). Descriptive Dev evidence; no winner is chosen here.

Mode rules (frozen in GEN before any official B2 result; score-dependent criteria are defined here and nowhere else):
  dense       V2 unchanged: swap justified only between local near-ties |cos_a - cos_b| < 1e-5.
  bm25        BM25 is deterministic for identical members and tokenizer up to floating-point summation order. Per chunk
              present on both sides |s_gcp - s_local| <= 1e-9 * max(1, |s_local|); a rank swap is justified only between
              chunks whose LOCAL scores differ by at most the same bound. No cosine rule is applied to BM25 scores.
  hybrid_rrf  A (both sides): fused == RRF(k=60)(dense leg, lexical leg)[:50], order (-score, chunk_id), scores equal
              exactly (same summation order). B: dense leg by the dense rule, lexical leg by the bm25 rule; fused swaps are
              then justified iff they are produced by the recomputation from those legs. No cosine rule on RRF scores.
  replay      E003D: selector `diverse` over the approved E000@GCP candidates (no QREL, no model, no index); A: the replay of
              the LOCAL E000 rankings reproduces the historical LOCAL E003D output exactly; B: final-ranking thresholds.
All modes: V2 rank thresholds on the final ranking (top-50 set overlap >= 0.99, top-10 exact order >= 0.95) and the V2
aggregate metric investigation threshold 0.005. Tolerance V2, metric definitions, deduplication, QREL and protocol unchanged.

usage (from phase11_research_initialization, PYTHONPATH=<source 45816586>/src):
  python gcp_stage_a_20261209/scripts/evaluate_exp_gcp.py --exp E011S --gcp-run <dir with exp_receipt.json, rankings.jsonl>
      --e000-gcp-run <dir> --out result.json [--gcp-identity --local-identity] [--gcp-vectors --local-vectors]
  python ... --exp E003D --e000-gcp-run <dir> --out result.json
"""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
STAGE = HERE.parent
PH = STAGE.parent
for p in (PH, PH / "wave1", PH / "wave2_completion", HERE, STAGE / "image" / "harness"):
    sys.path.insert(0, str(p))

import evaluate_e000_gcp as V2  # noqa: E402  frozen B1-V2 evaluator (checksum in 65_TOLERANCE_B1_V2_FREEZE.json)
from e000_metrics import METRICS, SERIES, aggregate, evaluate  # noqa: E402
from exp_config import EXPERIMENTS, PARENTS  # noqa: E402
from summarize import paths as local_paths  # noqa: E402
from wave1 import diverse, paired  # noqa: E402

VERSION = "SL26-GEN-EVAL-V1"
GEN = {
    "version": VERSION,
    "base_tolerance": V2.TOLERANCE,
    "dense_near_tie_cosine": V2.TOLERANCE["near_tie_score_delta"],
    "bm25_score_rel_tolerance": 1e-9,
    "rrf_k": 60, "rrf_depth": 50, "leg_depth": 50, "final_k": 10,
    "rrf_order": "(-score, chunk_id); fused scores compared exactly",
    "rank_thresholds_final_ranking": {"top50_set_overlap_mean_min": V2.TOLERANCE["top50_set_overlap_mean_min"],
                                      "top10_exact_order_query_share_min": V2.TOLERANCE["top10_exact_order_query_share_min"]},
    "aggregate_metric_abs_delta_investigate": V2.TOLERANCE["aggregate_metric_abs_delta_investigate"],
    "bootstrap": "wave1.paired: percentile, 10000 paired resamples, Random(1103), query order of the E000@GCP rankings file",
    "image_b2": "sha256:89d6ee7da04c59c5b0e16501b35348bc4803a0e94dc3cac536d0104e6e6ba842",
}
GCP_ROW_KEYS = {"qid", "groups", "status", "retrieval_mode", "chunk_top50", "chunk_top10", "union_chunk_depth", "latency_ms",
                "legs", "query_tokens_before_truncation"}
# E000@GCP official rankings (sl-research-e000-nhm6k, evidence object generation 1796886005374936, UPLOAD_RECEIPT.json)
E000_GCP_RANKINGS_SHA256 = "658a4d42b54aff1fa8c339241982902de124bd42b71b1f5b12642ec8d486699c"


# ---------------------------------------------------------------- inputs
def sha_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read_rows(path, gcp):
    out = {}
    for line in Path(path).read_text("utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            # GCP rows always carry status; historical LOCAL wave2 rows omit it (a failed local row was never saved)
            assert (r["status"] if gcp else r.get("status", "OK")) == "OK", f"failed query row {r.get('qid')}"
            if gcp:
                assert set(r) <= GCP_ROW_KEYS, f"GCP row carries fields beyond the inference contract: {set(r) - GCP_ROW_KEYS}"
            out[r["qid"]] = r
    return out


def leg(row, name):
    """(chunk_id, score) of one leg; GCP rows keep legs under 'legs', LOCAL rows at top level; dense key cosine|score."""
    if name == "final":
        items = row["chunk_top50"]
    elif "legs" in row:
        items = row["legs"][name]
    else:
        items = row[name]
    return [(c["chunk_id"], c["cosine"] if "cosine" in c else c["score"]) for c in items]


def qrels():
    from e000_execution import evidence_inputs
    _, q, files = evidence_inputs(V2.extended_members())
    return q, files


# ---------------------------------------------------------------- scoring (protocol SL26_DOC_E000_V1, unchanged)
def score_rows(rows, q, replay=False):
    """Per-query series; for the E003D replay series A is the selected ten (chunk_top10), series B the 50 candidates."""
    per = {}
    for qid, r in sorted(rows.items()):
        if replay:
            s = evaluate([c["document_id"] for c in r["chunk_top10"]], q[qid])
            s["unique_docs_from_top50_chunks"] = evaluate([c["document_id"] for c in r["chunk_top50"]], q[qid])[
                "unique_docs_from_top50_chunks"]
        else:
            s = evaluate([c["document_id"] for c in r["chunk_top50"]], q[qid])
        per[qid] = s
    return per, {name: aggregate([per[k][name]["metrics"] for k in sorted(per)]) for name in SERIES}


# ---------------------------------------------------------------- A: mechanism recomputation
def rrf_recompute(row):
    pos = {}
    for name in ("dense", "lexical"):
        for i, (cid, _) in enumerate(leg(row, name), 1):
            pos[cid] = pos.get(cid, 0.0) + 1.0 / (GEN["rrf_k"] + i)
    return sorted(pos.items(), key=lambda kv: (-kv[1], kv[0]))[:GEN["rrf_depth"]]


def mechanism(rows, mode, dense_depth=None):
    """dense_depth = min(50, index chunks); the harness asserts exactly this depth for every dense leg."""
    dense_depth = dense_depth or GEN["leg_depth"]
    bad = []
    for qid, r in rows.items():
        final = leg(r, "final")
        if [c["chunk_id"] for c in r["chunk_top10"]] != [c for c, _ in final[:GEN["final_k"]]]:
            bad.append((qid, "top10 != top50[:10]"))
        if len({c for c, _ in final}) != len(final) or any(a[1] < b[1] for a, b in zip(final, final[1:])):
            bad.append((qid, "final not unique/descending"))
        if mode == "hybrid_rrf":
            if rrf_recompute(r) != final:
                bad.append((qid, "fused != RRF(legs)"))
            if final != leg(r, "fused"):
                bad.append((qid, "final != fused leg"))
        if mode == "bm25" and "legs" in r and final != leg(r, "lexical"):
            bad.append((qid, "final != lexical leg"))
        if mode == "dense" and len(final) != dense_depth:
            bad.append((qid, "dense depth"))
        if mode in ("bm25", "hybrid_rrf") and len(leg(r, "lexical")) > GEN["leg_depth"]:
            bad.append((qid, "lexical depth"))
    return {"queries": len(rows), "violations": bad[:50], "pass": not bad}


# ---------------------------------------------------------------- B: replication rules
def bm25_close(a, b):
    return abs(a - b) <= GEN["bm25_score_rel_tolerance"] * max(1.0, abs(b))


def leg_compare(gcp, local, name, rule):
    """Per-leg replication: same chunk ids in order except justified swaps (dense: V2 near-tie; bm25: fp tolerance)."""
    exact_queries, diffs, score_bad, lengths = 0, [], [], []
    for qid in sorted(local):
        g, lo = leg(gcp[qid], name), leg(local[qid], name)
        lengths.append(len(g) == len(lo))
        if [c for c, _ in g] == [c for c, _ in lo]:
            exact_queries += 1
        lscore = dict(lo)
        for cid, s in g:
            if cid in lscore and rule == "bm25" and not bm25_close(s, lscore[cid]):
                score_bad.append({"qid": qid, "chunk": cid, "gcp": s, "local": lscore[cid]})
        for pos, ((gc, _), (lc, ls)) in enumerate(zip(g, lo)):
            if gc != lc:
                other = lscore.get(gc)
                if rule == "dense":
                    ok = other is not None and abs(ls - other) < GEN["dense_near_tie_cosine"]
                else:
                    ok = other is not None and bm25_close(other, ls)
                if not ok:
                    diffs.append({"qid": qid, "rank": pos + 1, "gcp": gc, "local": lc,
                                  "local_score_delta": None if other is None else abs(ls - other)})
    return {"leg": name, "rule": rule, "exact_order_queries": exact_queries, "same_length_all": all(lengths),
            "unjustified_differences": diffs[:50], "score_out_of_tolerance": score_bad[:50],
            "pass": all(lengths) and not diffs and not score_bad}


def final_thresholds(gcp, local):
    overlaps, exact10 = [], 0
    for qid in sorted(local):
        g, lo = [c for c, _ in leg(gcp[qid], "final")], [c for c, _ in leg(local[qid], "final")]
        overlaps.append(len(set(g) & set(lo)) / max(len(lo), 1))
        exact10 += [c["chunk_id"] for c in gcp[qid]["chunk_top10"]] == [c["chunk_id"] for c in local[qid]["chunk_top10"]]
    t = GEN["rank_thresholds_final_ranking"]
    res = {"top50_set_overlap_mean": mean(overlaps), "top10_exact_order_queries": exact10,
           "top10_exact_order_share": exact10 / len(local)}
    res["pass"] = (res["top50_set_overlap_mean"] >= t["top50_set_overlap_mean_min"]
                   and res["top10_exact_order_share"] >= t["top10_exact_order_query_share_min"])
    return res


def replication(mode, gcp, local, q, local_dir, replay=False):
    out = {"local_run": str(local_dir.relative_to(PH)), "local_rankings_sha256": sha_file(local_dir / "rankings.jsonl")}
    checks = {}
    out["final_thresholds"] = final_thresholds(gcp, local)
    checks["final_rank_thresholds"] = out["final_thresholds"]["pass"]
    if mode == "dense":
        out["dense_v2"] = V2.ranking_compare(gcp, local)
        checks["dense_only_near_tie_swaps"] = not out["dense_v2"]["non_near_tie_differences"]
    elif mode == "bm25":
        out["lexical"] = leg_compare(gcp, local, "final", "bm25")
        checks["bm25_rule"] = out["lexical"]["pass"]
    elif mode == "hybrid_rrf":
        out["dense_leg"] = leg_compare(gcp, local, "dense", "dense")
        out["lexical_leg"] = leg_compare(gcp, local, "lexical", "bm25")
        out["local_mechanism"] = mechanism(local, mode)
        checks.update(dense_leg=out["dense_leg"]["pass"], lexical_leg=out["lexical_leg"]["pass"],
                      local_fusion_recomputed=out["local_mechanism"]["pass"])
    _, gm = score_rows(gcp, q, replay)
    _, lm = score_rows(local, q, replay)
    official = json.loads((local_dir / "metrics.json").read_bytes())["metrics"]
    out["evaluator_reproduces_local_official_metrics"] = all(
        abs(lm[s][m]["value"] - official[s][m]["value"]) < 1e-12 for s in SERIES for m in official[s])
    out["aggregate_deltas_vs_local"] = {s: {m: gm[s][m]["value"] - lm[s][m]["value"] for m in METRICS} for s in SERIES}
    checks["evaluator_reproduces_local"] = out["evaluator_reproduces_local_official_metrics"]
    checks["aggregate_delta_within_investigation_threshold"] = all(
        abs(v) <= GEN["aggregate_metric_abs_delta_investigate"] for s in out["aggregate_deltas_vs_local"].values()
        for v in s.values())
    out["checks"] = checks
    out["status"] = "REPLICATED" if all(checks.values()) else "NOT_REPLICATED_INVESTIGATE"
    return out


# ---------------------------------------------------------------- A: integrity of the GCP run
def integrity(eid, receipt, rows, spec=None, parents=None, queries=73, mode="real", documents=105):
    """spec/parents/queries/mode/documents default to the signed constants; overridden only by the synthetic fixtures."""
    spec, parents = spec or EXPERIMENTS[eid], parents or PARENTS
    ix, inf, ck = receipt["index"], receipt["inference"], receipt.get("checkpoint", {})
    c = {
        "status_completed": receipt["status"] == "EXP_INFERENCE_COMPLETED",
        "run_mode": receipt["mode"] == mode,
        "harness_b2": receipt.get("harness") == "b2-unified",
        "payload_signed": ix["owner_payload_sha256"] == spec["payload_sha256"] == receipt["expect"]["payload_sha256"],
        "index_id": ix["index_id"] == spec["index_id"],
        "pipeline_binding": ix["pipeline_config_hash"] == spec["pipeline_config_hash"] == ck.get("pipeline_config_hash"),
        "index_sealed_verified": ix["state"] == "SEALED_VERIFIED" and ix["run"]["index_state"] == "SEALED",
        "documents": ix["documents"] == documents,
        "retrieval_mode": inf["retrieval_mode"] == spec["retrieval_mode"],
        "queries_ok": inf["successful"] == queries and len(rows) == queries and not inf.get("failed"),
        "qrel_not_in_runtime": inf.get("qrel_in_runtime") is False,
        "checkpoint_index_matches": all(ck.get("index", {}).get(k) == ix[k] for k in ("member_digest", "content_digest", "chunks")),
        # bm25 loads no model, so token truncation is not measured (None); every model-backed run must report 0
        "no_truncated_chunks": ix.get("truncated_chunks") == 0 if spec["retrieval_mode"] != "bm25" else ix.get("truncated_chunks") in (0, None),
    }
    if spec["expected_chunks"]:
        c["expected_chunks"] = ix["chunks"] == spec["expected_chunks"]
    mr = receipt.get("model_runtime") or {}
    if spec["retrieval_mode"] != "bm25":
        want = ("torch.bfloat16", "lasttoken") if spec["model"]["model_id"].startswith("Qwen") else (
            "torch.float32", "mean" if "e5" in spec["model"]["model_id"] else "cls")
        c["model_dtype_pooling"] = (mr.get("dtype"), mr.get("pooling_mode")) == want
        c["model_seq_batch"] = (mr.get("max_seq_length"), mr.get("batch_size")) == (512, 4)
    out = {"checks": c}
    if spec["parent"]:
        pin = parents[spec["parent"]]
        par = receipt["parent"]
        counts = ix["run"]["counts"]
        p = {
            "parent_restored_verified": par["state"] == "RESTORED_VERIFIED" and par["parent_approval_live"] == "ALLOWED",
            "parent_payload": par["approval_digest"] == pin["payload_sha256"],
            "parent_member_digest": par["index"]["member_digest"] == pin["member_digest"],
            "parent_content_digest": par["index"]["content_digest"] == pin["content_digest"],
            "parent_index_identity": par["index"]["index_identity"] == pin["index_identity"],
            "parent_checkpoint_json": par.get("checkpoint_json_sha256") == pin.get("checkpoint_json_sha256", par.get("checkpoint_json_sha256")),
            "child_member_eq_parent": ix["member_digest"] == pin["member_digest"],
            "reused_vectors_only": ix["new_document_vectors"] == 0 and counts.get("chunk:REUSED") == counts.get("embed:REUSED") == documents,
            "parent_raw_location": ix.get("parent_raw_location") == "MATCHED",
            "child_pipeline_binding": ix["pipeline_config_hash"] == spec["pipeline_config_hash"] != pin["pipeline_config_hash"],
        }
        out["parent"] = p
        c.update({f"parent:{k}": v for k, v in p.items()})
    out["mechanism"] = mechanism(rows, spec["retrieval_mode"], min(GEN["leg_depth"], ix["chunks"]))
    c["retrieval_mechanism"] = out["mechanism"]["pass"]
    out["pass"] = all(c.values())
    return out


# ---------------------------------------------------------------- E003D offline replay
def replay_rows(source_rows):
    """Selector over saved candidates only: the rows carry no judgments (GCP contract), no model, no index access."""
    out = {}
    for qid, r in source_rows.items():
        cands = [{"chunk_id": c["chunk_id"], "document_id": c["document_id"]} for c in r["chunk_top50"]]
        assert len(cands) == 50 and len({c["chunk_id"] for c in cands}) == 50
        sel = diverse(cands)
        assert len(sel) == 10 and len({c["chunk_id"] for c in sel}) == 10
        out[qid] = {"qid": qid, "groups": r["groups"], "status": "OK", "chunk_top50": r["chunk_top50"], "chunk_top10": sel}
    return out


# ---------------------------------------------------------------- C: science vs E000@GCP
def stats(xs):
    xs = sorted(xs)
    n = len(xs)

    def pct(p):
        k = (n - 1) * p
        f = math.floor(k)
        return xs[f] if f == k else xs[f] + (xs[f + 1] - xs[f]) * (k - f)
    return {"count": n, "mean": mean(xs), "p50": pct(0.5), "p95": pct(0.95), "min": xs[0], "max": xs[-1]}


def science(gcp, base, q, order, replay=False):
    per, metrics = score_rows(gcp, q, replay)
    bper, bmetrics = score_rows(base, q)
    comp = {s: {m: paired([per[k][s]["metrics"][m] for k in order], [bper[k][s]["metrics"][m] for k in order]) for m in METRICS}
            for s in SERIES}
    # V2.per_query labels its two sides gcp/local; here they are treatment/E000@GCP, so the labels are renamed.
    pq = json.loads(json.dumps(V2.per_query(per, bper, q)).replace('"gcp":', '"treatment":').replace('"local":', '"e000_gcp":'))
    cov = [v["candidate_coverage_top50"]["treatment"] for v in pq.values() if v["candidate_coverage_top50"]["treatment"] is not None]
    bcov = [v["candidate_coverage_top50"]["e000_gcp"] for v in pq.values() if v["candidate_coverage_top50"]["e000_gcp"] is not None]
    return {"metrics": metrics, "e000_gcp_metrics": bmetrics,
            "delta_vs_e000_gcp": {s: {m: metrics[s][m]["value"] - bmetrics[s][m]["value"] for m in METRICS} for s in SERIES},
            "paired_vs_e000_gcp": comp,
            "per_query_vs_e000_gcp": pq,
            "candidate_coverage_top50_macro": {"treatment": mean(cov), "e000_gcp": mean(bcov)},
            "unique_depth": {s: {"treatment": stats([per[k][s]["unique_depth"] for k in per]),
                                 "e000_gcp": stats([bper[k][s]["unique_depth"] for k in bper])} for s in SERIES},
            "shares": {"treatment": V2.series_shares(per), "e000_gcp": V2.series_shares(bper)}}


def runtime(receipt, rows):
    ix, inf = receipt["index"], receipt["inference"]
    lat = [r["latency_ms"]["encode_search_authorize"] for r in rows.values()]
    return {"latency_ms_encode_search_authorize": stats(lat), "chunks": ix["chunks"], "vectors": ix.get("vectors"),
            "new_document_vectors": ix.get("new_document_vectors"), "truncated_chunks": ix.get("truncated_chunks"),
            "truncated_queries": inf.get("truncated_queries"), "index_build_timing_s": ix.get("timing"),
            "chunk_characters": ix.get("chunk_characters"), "document_input_tokens": ix.get("document_input_tokens"),
            "inference_wall_seconds": inf.get("wall_seconds"), "inference_cpu_seconds": inf.get("cpu_seconds"),
            "lexical_shortfalls_at_50": inf.get("lexical_shortfalls_at_50"), "memory_after": inf.get("memory_after"),
            "union_chunk_depth": stats([r["union_chunk_depth"] for r in rows.values()]),
            "note": "GCP latency is environment evidence, not a method improvement over local hardware"}


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", required=True)
    ap.add_argument("--gcp-run", type=Path)
    ap.add_argument("--e000-gcp-run", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--gcp-identity")
    ap.add_argument("--local-identity")
    ap.add_argument("--gcp-vectors")
    ap.add_argument("--local-vectors")
    args = ap.parse_args()
    eid = args.exp
    q, qfiles = qrels()
    local = local_paths()
    base_path = args.e000_gcp_run / "rankings.jsonl"
    base = read_rows(base_path, gcp=True)
    order = list(base)
    assert len(order) == 73 and sha_file(base_path) == E000_GCP_RANKINGS_SHA256, "E000@GCP base is not the official nhm6k ranking"
    res = {"evaluator": VERSION, "gen": GEN, "experiment": eid, "qrel_projection_files_sha256": qfiles,
           "e000_gcp_rankings_sha256": sha_file(base_path), "evaluator_sha256": sha_file(__file__)}
    if eid == "E003D":
        gcp = replay_rows(base)
        mech_local = replay_rows(read_rows(local["E000"] / "rankings.jsonl", gcp=False))
        hist = read_rows(local["E003D"] / "rankings.jsonl", gcp=False)
        reproduce = all([c["chunk_id"] for c in mech_local[k]["chunk_top10"]] == [c["chunk_id"] for c in hist[k]["chunk_top10"]]
                        for k in hist)
        res["integrity"] = {"checks": {"input_is_e000_gcp_official_rankings": sha_file(base_path) == E000_GCP_RANKINGS_SHA256,
                                       "selector_sees_no_judgments":
                                       all("judgment" not in c for r in base.values() for c in r["chunk_top50"]),
                                       "local_replay_reproduces_historical_E003D": reproduce}}
        res["integrity"]["pass"] = all(res["integrity"]["checks"].values())
        res["replication"] = replication("replay", gcp, hist, q, local["E003D"], replay=True)
        res["science"] = science(gcp, base, q, order, replay=True)
        res["rankings_replay"] = {k: [c["chunk_id"] for c in v["chunk_top10"]] for k, v in sorted(gcp.items())}
    else:
        receipt = json.loads((args.gcp_run / "exp_receipt.json").read_bytes())
        assert receipt["experiment"] == eid
        gcp = read_rows(args.gcp_run / "rankings.jsonl", gcp=True)
        assert list(gcp.keys()) == order or set(gcp) == set(order)
        res["gcp_rankings_sha256"] = sha_file(args.gcp_run / "rankings.jsonl")
        res["integrity"] = integrity(eid, receipt, gcp)
        mode = EXPERIMENTS[eid]["retrieval_mode"]
        res["replication"] = replication(mode, gcp, read_rows(local[eid] / "rankings.jsonl", gcp=False), q, local[eid])
        rc = res["replication"]["checks"]
        lidx = json.loads((local[eid] / "index.json").read_bytes())
        if EXPERIMENTS[eid]["parent"]:
            # Reuse: the child's members ARE the parent's; identity follows from child GCP = child LOCAL = parent members and
            # the parent's own V2 identity + vector replication (E000@GCP evaluation). No new vectors exist to compare.
            e0 = json.loads((STAGE / "evidence/e000_official/E000_GCP_EVALUATION_V2.json").read_bytes())
            pin = PARENTS[EXPERIMENTS[eid]["parent"]]
            res["replication"]["reuse_identity"] = {
                "gcp_child_member_digest": receipt["index"]["member_digest"], "local_child_member_digest": lidx["member_digest"],
                "parent_member_digest": pin["member_digest"], "gcp_chunks": receipt["index"]["chunks"], "local_chunks": lidx["chunks"],
                "parent_identity_v2": e0["checks"].get("identity_v2"), "parent_vectors_v2": e0["checks"].get("vectors")}
            ri = res["replication"]["reuse_identity"]
            rc["reuse_identity"] = (ri["gcp_child_member_digest"] == ri["local_child_member_digest"] == ri["parent_member_digest"]
                                    and ri["gcp_chunks"] == ri["local_chunks"] and ri["parent_identity_v2"] is True
                                    and ri["parent_vectors_v2"] is True)
        else:
            # Fresh build: V2 identity and vectors are required; a missing input is a failed check, never a skipped one.
            rc["identity_v2"] = rc["vectors_v2"] = False
            if args.gcp_identity and args.local_identity:
                gi, li = json.loads(Path(args.gcp_identity).read_bytes()), json.loads(Path(args.local_identity).read_bytes())
                res["replication"]["identity_v2"] = V2.identity_compare(gi, li)
                rc["identity_v2"] = res["replication"]["identity_v2"]["pass"] and li["member_digest"] == lidx["member_digest"]
            if args.gcp_vectors and args.local_vectors:
                v = V2.vector_compare(args.gcp_vectors, args.local_vectors)
                res["replication"]["vectors"] = v
                rc["vectors_v2"] = (v["max_one_minus_cos"] <= V2.TOLERANCE["vector_max_one_minus_cos"]
                                    and v["median_one_minus_cos"] <= V2.TOLERANCE["vector_median_one_minus_cos"]
                                    and v["max_norm_abs_dev"] < V2.TOLERANCE["vector_norm_abs_dev"])
        res["replication"]["status"] = "REPLICATED" if all(rc.values()) else "NOT_REPLICATED_INVESTIGATE"
        res["science"] = science(gcp, base, q, order)
        res["runtime"] = runtime(receipt, gcp)
    res["summary"] = {"integrity": "PASS" if res["integrity"]["pass"] else "FAIL",
                      "replication": res["replication"]["status"], "replication_checks": res["replication"]["checks"]}
    args.out.write_text(json.dumps(res, indent=1, sort_keys=True, default=str), "utf-8")
    print(json.dumps(res["summary"]))


if __name__ == "__main__":
    main()
