"""Acceptance tests of SL26-GEN-EVAL-V1 on historical evidence and synthetic fixtures (local only, no GCP, no model).
Writes evidence/gen_eval/TEST_RESULT.json. Every test must PASS before the evaluator is frozen.
usage (from phase11_research_initialization, PYTHONPATH=<source 45816586>/src):
  python gcp_stage_a_20261209/scripts/test_evaluate_exp_gcp.py"""

import copy
import json
import sys
import traceback
from pathlib import Path

import evaluate_exp_gcp as G

STAGE = G.STAGE
E000_GCP = STAGE / "evidence/e000_official/gcp_evidence"
E000_EVAL = STAGE / "evidence/e000_official/E000_GCP_EVALUATION_V2.json"
SYN_GCP = STAGE / "evidence/b2/gcp/runs"
SYN_LOCAL = STAGE / "evidence/b2/local_rehearsal"
RESULTS = {}


def test(fn):
    try:
        detail = fn()
        RESULTS[fn.__name__] = {"result": "PASS", "detail": detail}
    except Exception as e:  # noqa: BLE001
        RESULTS[fn.__name__] = {"result": "FAIL", "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
    print(fn.__name__, RESULTS[fn.__name__]["result"])
    return fn


Q, _ = G.qrels()
LOCAL = G.local_paths()
BASE = G.read_rows(E000_GCP / "rankings.jsonl", gcp=True)
LOCAL_ROWS = {e: G.read_rows(p / "rankings.jsonl", gcp=False) for e, p in LOCAL.items()}


@test
def t01_e000_gcp_published_metrics_reproduced():
    _, m = G.score_rows(BASE, Q)
    pub = json.loads(E000_EVAL.read_bytes())["gcp_metrics"]
    assert m == pub, "metrics differ from the published E000@GCP evaluation"
    return {s: {k: v["value"] for k, v in m[s].items()} for s in m}


@test
def t02_local_official_metrics_reproduced_all_experiments():
    out = {}
    for eid, path in LOCAL.items():
        _, m = G.score_rows(LOCAL_ROWS[eid], Q, replay=(eid == "E003D"))
        off = json.loads((path / "metrics.json").read_bytes())["metrics"]
        d = max(abs(m[s][k]["value"] - off[s][k]["value"]) for s in off for k in off[s])
        assert d < 1e-12, (eid, d)
        out[eid] = d
    assert len(out) == 9
    return out


@test
def t03_paired_bootstrap_reproduces_local_comparisons():
    ref = json.loads((G.PH / "wave2_completion/paired_comparisons.json").read_bytes())
    order = list(LOCAL_ROWS["E000"])
    checked = 0
    base_per, _ = G.score_rows(LOCAL_ROWS["E000"], Q)
    for eid in ref:
        if "E000" not in ref[eid]:
            continue
        per, _ = G.score_rows(LOCAL_ROWS[eid], Q, replay=(eid == "E003D"))
        for s in G.SERIES:
            for k in G.METRICS:
                got = G.paired([per[q][s]["metrics"][k] for q in order], [base_per[q][s]["metrics"][k] for q in order])
                assert got == ref[eid]["E000"][s][k], (eid, s, k)
                checked += 1
    assert checked == 8 * 6
    return {"comparisons_checked": checked}


@test
def t04_e003d_replay_reproduces_historical_output():
    rep = G.replay_rows(LOCAL_ROWS["E000"])
    hist = LOCAL_ROWS["E003D"]
    assert all([c["chunk_id"] for c in rep[q]["chunk_top10"]] == [c["chunk_id"] for c in hist[q]["chunk_top10"]] for q in hist)
    _, m = G.score_rows(rep, Q, replay=True)
    off = json.loads((LOCAL["E003D"] / "metrics.json").read_bytes())["metrics"]
    assert all(abs(m[s][k]["value"] - off[s][k]["value"]) < 1e-12 for s in off for k in off[s])
    return {"queries": len(hist)}


@test
def t05_rrf_and_bm25_mechanism_on_local_history():
    rrf = G.mechanism(LOCAL_ROWS["E002R"], "hybrid_rrf")
    bm = G.mechanism(LOCAL_ROWS["E001L"], "bm25")
    dense = G.mechanism(LOCAL_ROWS["E000"], "dense")
    assert rrf["pass"] and bm["pass"] and dense["pass"], (rrf["violations"][:3], bm["violations"][:3], dense["violations"][:3])
    # local E002R lexical leg == local E001L ranking (same members, same BM25) under the frozen bm25 rule
    e2 = {q: {"chunk_top50": r["lexical"], "chunk_top10": r["lexical"][:10]} for q, r in LOCAL_ROWS["E002R"].items()}
    lc = G.leg_compare(e2, LOCAL_ROWS["E001L"], "final", "bm25")
    assert lc["pass"] and lc["exact_order_queries"] == 73
    return {"rrf_queries": rrf["queries"], "bm25_cross_check_exact": lc["exact_order_queries"]}


def perturb(rows, fn):
    rows = copy.deepcopy(rows)
    for r in rows.values():
        fn(r)
    return rows


@test
def t06_bm25_rule_negative_and_positive_fixtures():
    loc = LOCAL_ROWS["E001L"]
    noise = perturb(loc, lambda r: [c.__setitem__("score", c["score"] * (1 + 1e-13)) for c in r["chunk_top50"]])
    assert G.leg_compare(noise, loc, "final", "bm25")["pass"], "fp noise must pass"
    drift = perturb(loc, lambda r: [c.__setitem__("score", c["score"] * (1 + 1e-6)) for c in r["chunk_top50"]])
    assert not G.leg_compare(drift, loc, "final", "bm25")["pass"], "1e-6 relative drift must fail"
    q0 = next(q for q, r in loc.items() if abs(r["chunk_top50"][0]["score"] - r["chunk_top50"][1]["score"]) > 1e-6)
    swap = copy.deepcopy(loc)
    a = swap[q0]["chunk_top50"]
    a[0], a[1] = a[1], a[0]
    assert not G.leg_compare(swap, loc, "final", "bm25")["pass"], "non-tie swap must fail"
    ties = [(q, i) for q, r in loc.items() for i in range(len(r["chunk_top50"]) - 1)
            if r["chunk_top50"][i]["score"] == r["chunk_top50"][i + 1]["score"]]
    tie_result = None
    if ties:
        q1, i = ties[0]
        tie = copy.deepcopy(loc)
        b = tie[q1]["chunk_top50"]
        b[i], b[i + 1] = b[i + 1], b[i]
        tie_result = G.leg_compare(tie, loc, "final", "bm25")["pass"]
        assert tie_result, "swap of exactly tied scores must be justified"
    return {"exact_ties_in_history": len(ties), "tie_swap_justified": tie_result}


@test
def t07_dense_v2_rule_reproduces_published_e000_ranking():
    got = G.V2.ranking_compare(BASE, LOCAL_ROWS["E000"])
    pub = json.loads(E000_EVAL.read_bytes())["ranking"]
    assert got == pub
    rep = G.replication("dense", BASE, LOCAL_ROWS["E000"], Q, LOCAL["E000"])
    assert rep["status"] == "REPLICATED", rep["checks"]
    return {"top10_exact": got["top10_exact_order_queries"], "overlap": got["top50_set_overlap_mean"], "checks": rep["checks"]}


@test
def t08_rrf_fixture_negative():
    loc = LOCAL_ROWS["E002R"]
    bad = copy.deepcopy(loc)
    q0 = next(iter(bad))
    f = bad[q0]["chunk_top50"]
    f[0], f[5] = f[5], f[0]
    assert not G.mechanism(bad, "hybrid_rrf")["pass"], "fused order not from legs must fail"
    leg_bad = copy.deepcopy(loc)
    leg_bad[q0]["lexical"] = leg_bad[q0]["lexical"][1:]
    assert not G.mechanism(leg_bad, "hybrid_rrf")["pass"], "fused not recomputable from legs must fail"
    return {"query": q0}


def syn(short, name):
    return G.read_rows(SYN_GCP / short / "rankings.jsonl", gcp=True), G.read_rows(SYN_LOCAL / name / "rankings.jsonl", gcp=True)


@test
def t09_synthetic_fixtures_replication_paths():
    out = {}
    g, lo = syn("lp8mc", "E011S")
    chunks = json.loads((SYN_GCP / "lp8mc" / "exp_receipt.json").read_bytes())["index"]["chunks"]
    out["E011S_dense"] = G.leg_compare(g, lo, "final", "dense")["pass"] and G.mechanism(g, "dense", min(50, chunks))["pass"]
    g, lo = syn("4t46l", "E001L")
    out["E001L_bm25"] = G.leg_compare(g, lo, "final", "bm25")["pass"] and G.mechanism(g, "bm25")["pass"]
    g, lo = syn("ggwjb", "E002R")
    out["E002R_rrf"] = (G.mechanism(g, "hybrid_rrf")["pass"] and G.mechanism(lo, "hybrid_rrf")["pass"]
                        and G.leg_compare(g, lo, "dense", "dense")["pass"] and G.leg_compare(g, lo, "lexical", "bm25")["pass"])
    g, lo = syn("d4fgd", "E021H")
    out["E021H_rrf"] = G.mechanism(g, "hybrid_rrf")["pass"] and G.leg_compare(g, lo, "lexical", "bm25")["pass"]
    assert all(out.values()), out
    return out


def syn_integrity(short, eid):
    rec = json.loads((SYN_GCP / short / "exp_receipt.json").read_bytes())
    rows = G.read_rows(SYN_GCP / short / "rankings.jsonl", gcp=True)
    exp = rec["expect"]
    spec = dict(G.EXPERIMENTS[eid], payload_sha256=exp["payload_sha256"], index_id=exp["index_id"], expected_chunks=None,
                pipeline_config_hash=exp["pipeline_config_hash"])
    par = rec.get("parent")
    parents = None
    if par:
        parents = {spec["parent"]: {"payload_sha256": par["approval_digest"], "member_digest": par["index"]["member_digest"],
                                    "content_digest": par["index"]["content_digest"], "index_identity": par["index"]["index_identity"],
                                    "checkpoint_json_sha256": par["checkpoint_json_sha256"], "pipeline_config_hash": "e000-synthetic"}}
    return rec, rows, spec, parents


@test
def t10_integrity_on_synthetic_receipts_and_tamper():
    out = {}
    for short, eid in (("lp8mc", "E011S"), ("7q7jh", "E001"), ("4t46l", "E001L"), ("ggwjb", "E002R")):
        rec, rows, spec, parents = syn_integrity(short, eid)
        r = G.integrity(eid, rec, rows, spec=spec, parents=parents, queries=5, mode="synthetic", documents=6)
        failed = [k for k, v in r["checks"].items() if not v]
        assert r["pass"], (eid, failed)
        out[eid] = "PASS"
    rec, rows, spec, parents = syn_integrity("ggwjb", "E002R")
    t = copy.deepcopy(rec)
    t["index"]["member_digest"] = "0" * 64
    r = G.integrity("E002R", t, rows, spec=spec, parents=parents, queries=5, mode="synthetic", documents=6)
    assert not r["pass"] and not r["checks"]["parent:child_member_eq_parent"]
    t = copy.deepcopy(rec)
    t["index"]["new_document_vectors"] = 1
    assert not G.integrity("E002R", t, rows, spec=spec, parents=parents, queries=5, mode="synthetic", documents=6)["pass"]
    t = copy.deepcopy(rec)
    t["index"]["owner_payload_sha256"] = "1" * 64
    assert not G.integrity("E002R", t, rows, spec=spec, parents=parents, queries=5, mode="synthetic", documents=6)["pass"]
    out["tamper_negatives"] = "DETECTED"
    return out


@test
def t11_gcp_row_contract_rejects_judgments():
    p = STAGE / "evidence/gen_eval/_row_with_qrels.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    row = json.loads((E000_GCP / "rankings.jsonl").read_text("utf-8").splitlines()[0])
    row["qrels"] = {"X": 1}
    p.write_text(json.dumps(row) + "\n", "utf-8")
    try:
        G.read_rows(p, gcp=True)
    except AssertionError:
        return "REJECTED"
    finally:
        p.unlink()
    raise AssertionError("row with qrels accepted")


@test
def t12_e003d_gcp_replay_inputs_have_no_judgments_and_are_deterministic():
    a, b = G.replay_rows(BASE), G.replay_rows(BASE)
    assert a == b
    assert all("judgment" not in c for r in BASE.values() for c in r["chunk_top50"])
    return {"queries": len(a)}


if __name__ == "__main__":
    out = {"evaluator": G.VERSION, "evaluator_sha256": G.sha_file(G.__file__), "tests": RESULTS,
           "passed": sum(v["result"] == "PASS" for v in RESULTS.values()), "total": len(RESULTS)}
    d = STAGE / "evidence/gen_eval"
    d.mkdir(parents=True, exist_ok=True)
    (d / "TEST_RESULT.json").write_text(json.dumps(out, indent=1, sort_keys=True, default=str), "utf-8")
    print(json.dumps({"passed": out["passed"], "total": out["total"]}))
    sys.exit(0 if out["passed"] == out["total"] else 1)
