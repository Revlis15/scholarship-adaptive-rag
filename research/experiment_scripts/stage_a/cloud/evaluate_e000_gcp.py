"""Separate E000@GCP evaluation (local only; QREL never leaves this machine and never enters the inference runtime).

Scores GCP rankings with the frozen E000 metric protocol (e000_metrics.py, SL26_DOC_E000_V1) and the frozen Extended
Development QREL projection read by e000_execution.evidence_inputs (checksum-pinned), then applies the B1 tolerance that
the owner froze on 09/12 (packet 11) against the LOCAL_CPU E000 run. Tolerance is a constant here; it is not a parameter.

usage: python evaluate_e000_gcp.py --gcp-rankings R.jsonl --local-run <official_e000/runs/<id>> --out result.json
       [--gcp-identity id_gcp.json --local-identity id_local.json]   (from index_identity_xenv.py; Tolerance V2)
       [--gcp-vectors chunk_vectors.jsonl --local-vectors local_chunk_vectors.jsonl]
Run from phase11_research_initialization with PYTHONPATH=<source 45816586>/src (same as the local runner)."""

import argparse
import json
import math
import sys
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from e000_metrics import SERIES, aggregate, evaluate  # noqa: E402

TOLERANCE_V1 = {  # frozen 09/12 (packet 11, "Tolerance B1"); superseded by V2 before the official run, kept verbatim
    "identity_exact": ["documents", "chunks", "content_digest", "member_digest"],
    "vector_max_one_minus_cos": 1e-5, "vector_median_one_minus_cos": 1e-7, "vector_norm_abs_dev": 1e-6,
    "top50_set_overlap_mean_min": 0.99, "top10_exact_order_query_share_min": 0.95, "near_tie_score_delta": 1e-5,
    "aggregate_metric_abs_delta_investigate": 0.005,
}
# V2: owner-approved 2026-12-09 (~17:00Z) BEFORE the official E000@GCP run on the real corpus (64_TOLERANCE_B1_V2.md).
# Only change: the original rag.content_digest hashes md5(embedding::text), so it is replaced in the cross-environment
# exact list by comparison_digest (content_digest_xenv_v1, embedding values excluded, everything else kept) plus the
# supplementary exact digests; the original digests must still self-verify on each index. All other values unchanged.
TOLERANCE = {
    "version": "B1-V2",
    "identity_exact": ["documents", "chunks", "chunk_ids_sha256", "member_digest", "comparison_digest",
                       "supplementary.document_metadata", "supplementary.chunk_sets",
                       "supplementary.chunk_text_sha_section_path"],
    "identity_self_verified_each_index": ["member_digest_self_verified", "content_digest_self_verified"],
    "vector_max_one_minus_cos": 1e-5, "vector_median_one_minus_cos": 1e-7, "vector_norm_abs_dev": 1e-6,
    "top50_set_overlap_mean_min": 0.99, "top10_exact_order_query_share_min": 0.95, "near_tie_score_delta": 1e-5,
    "aggregate_metric_abs_delta_investigate": 0.005,
}


def rows(path):
    out = {}
    for line in Path(path).read_text("utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            assert r["status"] == "OK", f"failed query row {r.get('qid')}"
            out[r["qid"]] = r
    return out


def score(rank_rows, qrels):
    per, data = {}, []
    for qid, r in sorted(rank_rows.items()):
        docs = [c["document_id"] for c in r["chunk_top50"]]
        per[qid] = evaluate(docs, qrels[qid])
        data.append(per[qid])
    return per, {name: aggregate([d[name]["metrics"] for d in data]) for name in SERIES}


def identity_compare(gcp_id, local_id):
    def get(d, key):
        for part in key.split("."):
            d = d[part]
        return d
    exact = {k: {"gcp": get(gcp_id, k), "local": get(local_id, k), "equal": get(gcp_id, k) == get(local_id, k)}
             for k in TOLERANCE["identity_exact"]}
    selfv = {side: {k: d[k] for k in TOLERANCE["identity_self_verified_each_index"]} for side, d in (("gcp", gcp_id), ("local", local_id))}
    return {"exact": exact, "self_verified": selfv,
            "original_content_digest_equal_informational": gcp_id["content_digest"] == local_id["content_digest"],
            "pass": all(v["equal"] for v in exact.values()) and all(all(v.values()) for v in selfv.values())}


def per_query(gcp_per, local_per, qrels):
    out = {}
    for qid in sorted(local_per):
        positive = {d for d, g in qrels[qid].items() if g > 0}
        row = {}
        for s in SERIES:
            g, lo = gcp_per[qid][s], local_per[qid][s]
            row[s] = {"gcp": g["metrics"], "local": lo["metrics"],
                      "delta": {m: (None if g["metrics"][m] is None else g["metrics"][m] - lo["metrics"][m]) for m in g["metrics"]},
                      "duplicate_rate": {"gcp": g["duplicate_rate"], "local": lo["duplicate_rate"]},
                      "unjudged_chunks": {"gcp": g["unjudged_chunks"], "local": lo["unjudged_chunks"]},
                      "unique_depth": {"gcp": g["unique_depth"], "local": lo["unique_depth"]}}
        cov = lambda per: (len(positive & {d["document_id"] for d in per[qid]["unique_docs_from_top50_chunks"]["documents"]})
                           / len(positive)) if positive else None
        row["candidate_coverage_top50"] = {"gcp": cov(gcp_per), "local": cov(local_per)}
        out[qid] = row
    return out


def series_shares(per):
    res = {}
    for s in SERIES:
        rows = [per[q][s] for q in per]
        chunks = sum(r["chunk_count"] for r in rows)
        res[s] = {"duplicate_share": 1 - sum(r["unique_depth"] for r in rows) / chunks,
                  "unjudged_chunk_share": sum(r["unjudged_chunks"] for r in rows) / chunks}
    return res


def ranking_compare(gcp, local):
    overlaps, exact10, diffs = [], 0, []
    for qid in sorted(local):
        g = [(c["chunk_id"], c["cosine"]) for c in gcp[qid]["chunk_top50"]]
        lo = [(c["chunk_id"], c["cosine"]) for c in local[qid]["chunk_top50"]]
        overlaps.append(len({c for c, _ in g} & {c for c, _ in lo}) / max(len(lo), 1))
        if [c for c, _ in g[:10]] == [c for c, _ in lo[:10]]:
            exact10 += 1
        lscore = dict(lo)
        for pos, ((gc, gs), (lc, ls)) in enumerate(zip(g, lo)):
            if gc != lc:  # a swap is acceptable only between near-ties
                other = lscore.get(gc)
                delta = abs(ls - other) if other is not None else math.inf
                diffs.append({"qid": qid, "rank": pos + 1, "gcp": gc, "local": lc, "local_score_delta": delta,
                              "near_tie": delta < TOLERANCE["near_tie_score_delta"]})
    cos_delta = [abs(gs - dict((c["chunk_id"], c["cosine"]) for c in local[q]["chunk_top50"])[gc])
                 for q in local for gc, gs in ((c["chunk_id"], c["cosine"]) for c in gcp[q]["chunk_top50"])
                 if gc in {c["chunk_id"] for c in local[q]["chunk_top50"]}]
    return {"queries": len(local), "top50_set_overlap_mean": sum(overlaps) / len(overlaps),
            "top10_exact_order_queries": exact10, "top10_exact_order_share": exact10 / len(local),
            "rank_differences": len(diffs), "non_near_tie_differences": [d for d in diffs if not d["near_tie"]][:50],
            "cosine_abs_delta_max": max(cos_delta) if cos_delta else None,
            "cosine_abs_delta_median": median(cos_delta) if cos_delta else None}


def vector_compare(gcp_path, local_path):
    def load(p):
        return {r["chunk_id"]: r["embedding"] for r in map(json.loads, Path(p).read_text("utf-8").splitlines()) if r}
    g, lo = load(gcp_path), load(local_path)
    assert set(g) == set(lo), "chunk id sets differ"
    one_minus, norm_dev = [], []
    for cid, a in g.items():
        b = lo[cid]
        na, nb = math.sqrt(math.fsum(x * x for x in a)), math.sqrt(math.fsum(x * x for x in b))
        one_minus.append(1 - math.fsum(x * y for x, y in zip(a, b)) / (na * nb))
        norm_dev.append(abs(na - 1))
    return {"chunks": len(g), "max_one_minus_cos": max(one_minus), "median_one_minus_cos": median(one_minus),
            "max_norm_abs_dev": max(norm_dev)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gcp-rankings", required=True)
    ap.add_argument("--local-run", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--gcp-identity")
    ap.add_argument("--local-identity")
    ap.add_argument("--gcp-vectors")
    ap.add_argument("--local-vectors")
    args = ap.parse_args()
    from e000_execution import evidence_inputs  # checksum-pinned frozen QREL projection (local only)
    local = rows(args.local_run / "rankings.jsonl")
    gcp = rows(args.gcp_rankings)
    assert set(gcp) == set(local) and len(local) == 73, "query sets differ"
    assert all(set(r) <= {"qid", "groups", "status", "chunk_top50", "chunk_top10", "query_tokens_before_truncation", "latency_ms"}
               for r in gcp.values()), "GCP rankings carry fields beyond the inference contract (e.g. judgments)"
    _, qrels, files = evidence_inputs(extended_members())
    gcp_per, gcp_metrics = score(gcp, qrels)
    local_per, local_metrics = score(local, qrels)
    official_local = json.loads((args.local_run / "metrics.json").read_bytes())["metrics"]
    reproduces_local = all(abs(local_metrics[s][m]["value"] - official_local[s][m]["value"]) < 1e-12
                           for s in SERIES for m in official_local[s])
    deltas = {s: {m: gcp_metrics[s][m]["value"] - local_metrics[s][m]["value"] for m in local_metrics[s]} for s in SERIES}
    result = {"tolerance": TOLERANCE, "qrel_projection_files_sha256": files, "evaluator_reproduces_local_official_metrics": reproduces_local,
              "gcp_metrics": gcp_metrics, "local_metrics": local_metrics, "aggregate_deltas": deltas,
              "tolerance_v1_superseded": TOLERANCE_V1,
              "ranking": ranking_compare(gcp, local), "per_query": per_query(gcp_per, local_per, qrels),
              "shares": {"gcp": series_shares(gcp_per), "local": series_shares(local_per)}}
    checks = {
        "evaluator_reproduces_local": reproduces_local,
        "top50_overlap": result["ranking"]["top50_set_overlap_mean"] >= TOLERANCE["top50_set_overlap_mean_min"],
        "top10_order": result["ranking"]["top10_exact_order_share"] >= TOLERANCE["top10_exact_order_query_share_min"],
        "only_near_tie_swaps": not result["ranking"]["non_near_tie_differences"],
        "aggregate_delta_within_investigation_threshold": all(abs(v) <= TOLERANCE["aggregate_metric_abs_delta_investigate"]
                                                              for s in deltas.values() for v in s.values()),
    }
    if args.gcp_identity and args.local_identity:
        result["identity"] = identity_compare(json.loads(Path(args.gcp_identity).read_bytes()),
                                              json.loads(Path(args.local_identity).read_bytes()))
        checks["identity_v2"] = result["identity"]["pass"]
    if args.gcp_vectors and args.local_vectors:
        result["vectors"] = vector_compare(args.gcp_vectors, args.local_vectors)
        checks["vectors"] = (result["vectors"]["max_one_minus_cos"] <= TOLERANCE["vector_max_one_minus_cos"]
                             and result["vectors"]["median_one_minus_cos"] <= TOLERANCE["vector_median_one_minus_cos"]
                             and result["vectors"]["max_norm_abs_dev"] < TOLERANCE["vector_norm_abs_dev"])
    result["checks"] = checks
    result["consistency"] = "PASS" if all(checks.values()) else "FAIL_OR_INVESTIGATE"
    args.out.write_text(json.dumps(result, indent=1, sort_keys=True), "utf-8")
    print(json.dumps({"consistency": result["consistency"], "checks": checks}))


def extended_members():
    """The 105 Extended Internal document ids from the signed GCP payload entries (identical to the local payload)."""
    p = ROOT / "claude_gcp_standardization_20261209/14_GCP_UNSIGNED_PACKAGES/E000/allowlist-v2.unsigned.json"
    return {e["document_id"] for e in json.loads(p.read_bytes())["entries"]}


if __name__ == "__main__":
    main()
