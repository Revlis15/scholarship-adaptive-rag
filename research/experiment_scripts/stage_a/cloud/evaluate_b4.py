"""SL26-GEN-EVAL-V1.1-B4 — B4 evaluation plan (frozen BEFORE any official B4 execution; doc 82).

Applies SL26-GEN-EVAL-V1 (frozen, sha 13ffe0aa…, imported read-only, never edited) and its documented amendment V1.1
(truncation equivalence replaces the V1 zero-truncation check) to the three new GCP-only combination treatments E021H, E021O,
E021T. They have NO official local reference, so no cross-environment replication outcome is produced for them.

Classes (reported separately, never merged):
  A  INTEGRITY + APPROVED CONFIGURATION: V1 integrity checks (signed payload, pipeline binding, sealed+verified index, 105
     documents, 73 queries, retrieval mode, QREL never in runtime, checkpoint = index, fp32/cls/512/batch 4, retrieval mechanism
     recomputed from the run's own legs) with `no_truncated_chunks` replaced per V1.1, plus configuration recomputation
     (scripts/b4_config_check.py, frozen expected values in evidence/b4_official/config_recompute/expected_<EXP>.json):
     chunk_ids_sha256, chunk count, chunking hash, parser key, section scopes (E021T), token-count maximum, receipt truncation
     count; vectors: count = chunks, dimension 1024, |norm-1| < 1e-6; model key = E004M@GCP model key (same signed model);
     input lineage: staged pin object = the uploaded pin (generation + SHA-256) of this experiment.
  B  PARENT IDENTITY / REUSE (E021H only): exact official E004M@GCP checkpoint (sl-research-b2-vpzbb, checkpoint.json sha
     b0f58527…), parent payload/member/content/index identity, child members = parent members, 0 new document vectors,
     parent raw location matched, child pipeline binding differs from the parent's; truncation lineage = parent evidence
     (V1.1 PARENT rule against evidence/b2_official/truncation/gcp_E004M.json).
     Fresh builds E021O/E021T: truncation is measured and recorded (V1.1 CONFIG_ONLY) and must use the signed tokenizer
     configuration (model, revision, tokenizer bytes, max_seq_length 512, prefix, side, policy = E004M@GCP evidence); the
     truncated count is NOT required to equal E004M's (different chunking treatment).
  C  SCIENCE: treatment vs E004M@GCP (primary) and vs E000@GCP, both via V1.science (protocol SL26_DOC_E000_V1 metrics,
     Series A docs_from_top10_chunks and B unique_docs_from_top50_chunks, QREL projection, candidate depth 50, final depth 10,
     paired percentile bootstrap 10 000 resamples Random(1103) in the E000@GCP query order). Exploratory Dev only.
     Interaction (exploratory): per query i, d_i = (T_i - E004M_i) - (B_i - E000_i), with pairs
       E021H: B = E002R@GCP (hybrid on E5),  E021O: B = E011O@GCP (overlap on E5),  E021T: B = E001@GCP (structure on E5);
     point estimate mean(d) and CI from wave1.paired(x, y) with x_i = T_i - E004M_i, y_i = B_i - E000_i (same seed, same
     resampling); never from CI endpoints of separate comparisons.
Outcome labels: INTEGRITY PASS|FAIL; B4 status VERIFIED_CONFIGURATION (+ _WITH_KNOWN_TRUNCATION_LIMITATION when truncation is
recorded non-empty) or FAILED_INTEGRITY; replication = NOT_APPLICABLE_NO_LOCAL_REFERENCE (never REPLICATED).

usage (from phase11_research_initialization, PYTHONPATH=<source 45816586>/src, python -s):
  python gcp_stage_a_20261209/scripts/evaluate_b4.py --exp E021H
  python gcp_stage_a_20261209/scripts/evaluate_b4.py --selftest     (plan regression on existing official evidence)"""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE = HERE.parent
sys.path.insert(0, str(HERE))
import evaluate_exp_gcp as V1  # noqa: E402
import evaluate_exp_gcp_amend_v1_1 as V11  # noqa: E402

VERSION = "SL26-GEN-EVAL-V1.1-B4"
V1_SHA = "13ffe0aaa3276dd6747951c347927ef29f952c40def67e42c64d5f86a20b0f0f"
assert V1.sha_file(HERE / "evaluate_exp_gcp.py") == V1_SHA, "V1 changed"
V11_SHA = V1.sha_file(HERE / "evaluate_exp_gcp_amend_v1_1.py")
B2EV, B4EV = STAGE / "evidence" / "b2_official", STAGE / "evidence" / "b4_official"
RUNS = {"E000": STAGE / "evidence/e000_official/gcp_evidence", **{e: B2EV / "runs" / e for e in ("E011O", "E001", "E002R", "E004M")},
        **{e: B4EV / "runs" / e for e in ("E021H", "E021O", "E021T")}}
# Official E004M@GCP (sl-research-b2-vpzbb) checkpoint record as stored in GCS (db-state/exp/e004m/20261211T034106Z-...-vpzbb/)
E004M_PIN = dict(V1.PARENTS["E004M"], **{
    "checkpoint_json_sha256": "b0f58527d61c38d373089423eb136d8fc9a74636f13a4e15d71ad075fdde5ba3",
    "db_dump_sha256": "a754064a8945bdef040e22426aea7e5c25c5c149868a47dd5be941611e3bb110",
    "binding_sha256": "49dc233fcb1178fe4160b614ce9ff9ec90b26a9917337be1912f9e604a32a6b0",
    "member_digest": "44fcd0521829118695cf5a7f1acc4815d2393bbd903e1a228a7ba15d50ab62ef",
    "content_digest": "390b27b08ebb60d1250791f8984aea0e50dc4f38950e974f82e8475f89a8d5ab",
    "index_identity": "14c140b25e857f9b5487146c20309f58743642b7a425142b7d55d9963c1d565e",
    "model_key": "b97c101900b4b27e3a2690f687fc83d602e124fa2a1bb7758fcbfc01b224f288", "chunks": 438})
INTERACTION = {"E021H": "E002R", "E021O": "E011O", "E021T": "E001"}
CONFIG_KEYS = V11.CONFIG_KEYS


def jload(p):
    return json.loads(Path(p).read_text("utf-8"))


def config_checks(eid, receipt, run_dir, expected):
    ix = receipt["index"]
    c = {
        "chunk_ids_sha256_eq_recompute": ix["chunk_ids_sha256"] == expected["chunk_ids_sha256"],
        "chunks_eq_recompute": ix["chunks"] == expected["chunks"],
        "chunking_hash_eq_recompute": ix["chunking_hash"] == expected["chunking_hash"],
        "parser_key_eq_recompute": ix["parser_key"] == expected["parser_key"],
        "section_scopes_eq_recompute": ix.get("section_scopes") == expected["section_scopes"],
        "token_max_eq_recompute": ix["document_input_tokens"]["max"] == expected["token_count_max"],
        "truncated_count_eq_recompute": ix["truncated_chunks"] == expected["truncated_count"],
        "locator_round_trip_exact": ix.get("sanitized_locator_round_trip") == "EXACT",
        "model_key_eq_e004m": ix["model_key"] == E004M_PIN["model_key"],
        "vectors_eq_chunks": ix["vectors"] == ix["chunks"],
    }
    vec = {}
    if (run_dir / "chunk_vectors.jsonl").exists():  # fresh builds export their vectors; reuse exports none (no new vectors)
        dims, worst, n = set(), 0.0, 0
        for line in (run_dir / "chunk_vectors.jsonl").read_text("utf-8").splitlines():
            r = json.loads(line)
            e = r["embedding"]
            dims.add(len(e))
            worst = max(worst, abs(math.sqrt(sum(x * x for x in e)) - 1))
            n += 1
        vec = {"vectors": n, "dims": sorted(dims), "max_norm_abs_dev": worst}
        c["vector_dim_1024_normalized"] = dims == {1024} and worst < 1e-6 and n == ix["chunks"]
    staging = jload(run_dir / "exp_staging.json")
    hand = sorted((B4EV / "handoff").glob(f"{eid}_*.json"))
    hand = [h for h in hand if "restore" not in h.name]
    pin = jload(B4EV / "inputs" / f"inputs_{eid}.json")["input_pins"]
    c["input_lineage_pin"] = (staging["pin_object"] == {"object": pin["object"], "generation": pin["generation"], "sha256": pin["sha256"]}
                              and len(hand) == 1)
    return c, vec


def truncation_gate(eid, receipt, expected):
    spec = V1.EXPERIMENTS[eid]
    parent_ev = jload(B2EV / "truncation" / "gcp_E004M.json")
    count = receipt["index"].get("truncated_chunks")
    if spec["parent"]:
        te = V11.truncation_equivalence(spec["retrieval_mode"], expected, parent_ev, count, "PARENT")
        te["parent_lineage"] = {"evidence": "b2_official/truncation/gcp_E004M.json", "truncated": parent_ev["truncated"]}
        return te
    te = V11.truncation_equivalence(spec["retrieval_mode"], expected, None, count)
    diff = [k for k in CONFIG_KEYS if expected.get(k) != parent_ev.get(k)]
    te["signed_tokenizer_configuration"] = "MATCH" if not diff else f"DIFFERS {diff}"
    te["receipt_count_eq_evidence"] = count == expected["truncated_count"]
    te["truncated"] = expected["truncated"]
    if diff or not te["receipt_count_eq_evidence"]:
        te["status"] = "FAIL"
    return te


def interaction(rows, per, order, eid):
    b = INTERACTION[eid]
    out = {}
    for s in V1.SERIES:
        out[s] = {}
        for m in V1.METRICS:
            x = [per[eid][k][s]["metrics"][m] - per["E004M"][k][s]["metrics"][m] for k in order]
            y = [per[b][k][s]["metrics"][m] - per["E000"][k][s]["metrics"][m] for k in order]
            r = V1.paired(x, y)
            out[s][m] = {"interaction": r["absolute"], "paired_bootstrap_95": r["paired_bootstrap_95"],
                         "treatment_effect_on_bge": sum(x) / len(x), "treatment_effect_on_e5": sum(y) / len(y),
                         "queries_positive": r["improved"], "queries_negative": r["declined"], "queries_zero": r["unchanged"]}
    return {"contrast": f"({eid} - E004M) - ({b} - E000)", "pair": b, "series": out,
            "note": "exploratory Dev treatment-interaction; per-query difference-in-differences bootstrap; not confirmatory"}


def evaluate(eid):
    spec = V1.EXPERIMENTS[eid]
    q, qfiles = V1.qrels()
    rows = {k: V1.read_rows(RUNS[k] / "rankings.jsonl", gcp=True) for k in ("E000", "E004M", INTERACTION[eid], eid)}
    assert V1.sha_file(RUNS["E000"] / "rankings.jsonl") == V1.E000_GCP_RANKINGS_SHA256
    order = list(rows["E000"])
    receipt = jload(RUNS[eid] / "exp_receipt.json")
    assert receipt["experiment"] == eid and set(rows[eid]) == set(order)
    expected = jload(B4EV / "config_recompute" / f"expected_{eid}.json")
    res = {"evaluator": VERSION, "v1_sha256": V1_SHA, "v1_1_sha256": V11_SHA, "evaluator_sha256": V1.sha_file(Path(__file__)),
           "experiment": eid, "qrel_projection_files_sha256": qfiles, "rankings_sha256": {k: V1.sha_file(RUNS[k] / "rankings.jsonl") for k in rows}}
    integ = V1.integrity(eid, receipt, rows[eid], parents={**V1.PARENTS, "E004M": E004M_PIN})
    checks = integ["checks"]
    v1_flag = checks.pop(V11.REPLACED, None)
    te = truncation_gate(eid, receipt, expected)
    checks["truncation_v1_1"] = te["status"] in V11.GATE_OK | {"CONFIG_ONLY"}
    cfg, vec = config_checks(eid, receipt, RUNS[eid], expected)
    checks.update({f"config:{k}": v for k, v in cfg.items()})
    res["integrity"] = {"checks": checks, "v1_no_truncated_chunks_raw": v1_flag, "parent": integ.get("parent"),
                        "mechanism": integ["mechanism"], "vectors": vec, "truncation": te, "pass": all(checks.values())}
    res["replication"] = {"status": "NOT_APPLICABLE_NO_LOCAL_REFERENCE",
                          "note": "new GCP-only combination treatment; no official LOCAL_CPU run exists; never reported as replicated"}
    if spec["parent"]:
        res["parent_reuse"] = {"status": "VERIFIED" if all(v for k, v in checks.items() if k.startswith("parent:")) else "FAILED",
                               "parent_execution": "sl-research-b2-vpzbb", "parent_pin": E004M_PIN}
    res["science_vs_e004m"] = json.loads(json.dumps(V1.science(rows[eid], rows["E004M"], q, order)).replace("e000_gcp", "e004m_gcp"))
    res["science_vs_e000"] = V1.science(rows[eid], rows["E000"], q, order)
    per = {k: V1.score_rows(r, q)[0] for k, r in rows.items()}
    res["interaction"] = interaction(rows, per, order, eid)
    res["runtime"] = V1.runtime(receipt, rows[eid]) | {"cpu_model": receipt["runtime_profile"]["cpu_model"],
                                                      "latency_split_ms": receipt["inference"]["latency_ms"]}
    lim = te["status"] == "PASS_WITH_KNOWN_LIMITATION" or (te["status"] == "CONFIG_ONLY" and te.get("truncated_count"))
    res["outcome"] = ("VERIFIED_CONFIGURATION" + ("_WITH_KNOWN_TRUNCATION_LIMITATION" if lim else "")) if res["integrity"]["pass"] \
        else "FAILED_INTEGRITY"
    B4EV.joinpath("eval").mkdir(parents=True, exist_ok=True)
    (B4EV / "eval" / f"{eid}.json").write_text(json.dumps(res, indent=1, sort_keys=True, default=str), "utf-8")
    a = res["science_vs_e004m"]["paired_vs_e004m_gcp"]["docs_from_top10_chunks"]
    print(json.dumps({"exp": eid, "outcome": res["outcome"], "integrity": res["integrity"]["pass"], "truncation": te["status"],
                      "failed": [k for k, v in checks.items() if not v],
                      "vs_E004M_A": {m: [round(a[m]["absolute"], 4)] + [round(x, 4) for x in a[m]["paired_bootstrap_95"]] for m in V1.METRICS}}))
    return res


def selftest():
    """Plan regression on existing official evidence (no B4 run needed): the truncation and interaction machinery."""
    t = {}
    e4 = jload(B2EV / "truncation" / "gcp_E004M.json")
    exp = {e: jload(B4EV / "config_recompute" / f"expected_{e}.json") for e in ("E021H", "E021O", "E021T")}
    fake = {"index": {"truncated_chunks": 1}}
    t["E021H_parent_lineage_inherited"] = truncation_gate("E021H", fake, exp["E021H"])["status"] == "PASS_WITH_KNOWN_LIMITATION"
    t["E021H_extra_truncation_fails"] = truncation_gate("E021H", {"index": {"truncated_chunks": 2}}, exp["E021H"])["status"] == "FAIL"
    t["E021O_config_only_recorded"] = truncation_gate("E021O", fake, exp["E021O"])["status"] == "CONFIG_ONLY"
    bad = dict(exp["E021T"], max_seq_length=256)
    t["E021T_changed_max_seq_fails"] = truncation_gate("E021T", fake, bad)["status"] == "FAIL"
    t["E021T_receipt_count_mismatch_fails"] = truncation_gate("E021T", {"index": {"truncated_chunks": 0}}, exp["E021T"])["status"] == "FAIL"
    t["config_keys_equal_e004m"] = all(exp[e].get(k) == e4.get(k) for e in exp for k in CONFIG_KEYS)
    # interaction identity: T = E004M gives (0) - (B - E000) = -(B - E000) exactly
    q, _ = V1.qrels()
    rows = {k: V1.read_rows(RUNS[k] / "rankings.jsonl", gcp=True) for k in ("E000", "E004M", "E002R")}
    rows["E021H"] = rows["E004M"]
    order = list(rows["E000"])
    per = {k: V1.score_rows(r, q)[0] for k, r in rows.items()}
    it = interaction(rows, per, order, "E021H")["series"]["docs_from_top10_chunks"]["doc_ndcg_linear_at_10"]
    t["interaction_identity"] = abs(it["interaction"] + it["treatment_effect_on_e5"]) < 1e-12 and it["treatment_effect_on_bge"] == 0
    out = {"evaluator": VERSION, "tests": t, "passed": sum(t.values()), "total": len(t)}
    B4EV.mkdir(parents=True, exist_ok=True)
    (B4EV / "EVAL_B4_SELFTEST.json").write_text(json.dumps(out, indent=1, sort_keys=True), "utf-8")
    print(json.dumps(out))
    return out["passed"] == out["total"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(0 if selftest() else 1)
    evaluate(a.exp)
