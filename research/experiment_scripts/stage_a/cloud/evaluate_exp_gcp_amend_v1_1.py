"""SL26-GEN-EVAL-V1.1 — documented POST-EXECUTION amendment of SL26-GEN-EVAL-V1 (owner decision 11/12/2026, option a).

What changes: ONLY the V1 integrity check `no_truncated_chunks` (truncated_chunks == 0 for model-backed runs). It was added by
the evaluator author, is not part of the original scientific protocol, and contradicts the accepted E000@GCP baseline
(truncated_chunks = 1). It is replaced by TRUNCATION EQUIVALENCE against the reference (historical LOCAL index for fresh builds,
sealed parent for reuse). Everything else is the V1 outcome, read unchanged from the V1 result files.

Unchanged: V1 file (sha 13ffe0aa…), its results and FLAG outcomes (kept side by side), metrics, QREL, dedup, Tolerance V2,
scientific configurations. This amendment was written AFTER the official B2 results were seen; it is a post-execution
correction, not a pre-execution protocol change. No official execution is re-run.

Truncation equivalence (evidence from scripts/truncation_evidence.py; per-chunk, not counts):
  HOLD                      required evidence missing
  FAIL                      model id/revision, tokenizer file bytes, max_seq_length, prefix, truncation side/policy differ;
                            truncated set (chunk_id, text_sha256, tokens_before_truncation) differs in any element (same count
                            but other chunks, or additional truncation); receipt count != evidence count
  PASS                      sets equal and empty
  PASS_WITH_KNOWN_LIMITATION sets equal and non-empty (historical truncation reproduced exactly)
  NOT_APPLICABLE            bm25-only: no model in the retrieval runtime (parent truncation recorded as lineage)
  CONFIG_ONLY               new experiment without a reference: evaluated against the approved configuration only;
                            never reported as cross-environment replication
usage: python evaluate_exp_gcp_amend_v1_1.py            (B2 re-evaluation; writes evidence/b2_official/eval_v1_1/)
       python evaluate_exp_gcp_amend_v1_1.py --selftest (focused regression)"""

import copy
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
EV = HERE / "evidence" / "b2_official"
VERSION = "SL26-GEN-EVAL-V1.1"
V1_SHA = "13ffe0aaa3276dd6747951c347927ef29f952c40def67e42c64d5f86a20b0f0f"
REPLACED = "no_truncated_chunks"
CONFIG_KEYS = ("model_id", "revision", "max_seq_length", "passage_prefix", "tokenizer_files_sha256", "truncation_side", "policy")
GATE_OK = {"PASS", "PASS_WITH_KNOWN_LIMITATION", "NOT_APPLICABLE"}
# experiment -> (mode, GCP evidence, reference evidence, reference kind, parent lineage evidence)
B2 = {"E011S": ("dense", "gcp_E011S", "local_E011S", "LOCAL", None),
      "E011O": ("dense", "gcp_E011O", "local_E011O", "LOCAL", None),
      "E001": ("dense", "gcp_E001", "local_E001", "LOCAL", None),
      "E001L": ("bm25", None, None, "PARENT", "gcp_E001L_parent_lineage"),
      "E002R": ("hybrid_rrf", "gcp_E002R", "gcp_E000_nhm6k", "PARENT", "gcp_E000_nhm6k"),
      # B3 (same rule, added 2026-12-11 before E004Q official; rule logic unchanged)
      "E004M": ("dense", "gcp_E004M", "local_E004M", "LOCAL", None),
      "E004Q": ("dense", "gcp_E004Q", "local_E004Q", "LOCAL", None)}
BATCHES = {"B2": (("E011S", "E011O", "E001", "E001L", "E002R", "E003D"), "SUMMARY.json"), "B3": (("E004M", "E004Q"), "SUMMARY_B3.json")}


def tset(ev):
    return sorted((t["chunk_id"], t["text_sha256"], t["tokens_before_truncation"]) for t in ev["truncated"])


def truncation_equivalence(mode, gcp, ref, receipt_count, ref_kind="LOCAL"):
    if mode == "bm25":
        return {"status": "NOT_APPLICABLE", "reason": "no embedding model in the bm25 retrieval runtime"}
    if gcp is None or receipt_count is None:
        return {"status": "HOLD", "reason": "required truncation evidence missing"}
    if ref is None:
        return {"status": "CONFIG_ONLY", "truncated_count": gcp["truncated_count"],
                "reason": "no reference: judged against the approved configuration only; not a replication claim"}
    diff = [k for k in CONFIG_KEYS if gcp.get(k) != ref.get(k)]
    if diff:
        return {"status": "FAIL", "reason": f"configuration differs: {diff}"}
    if receipt_count != gcp["truncated_count"]:
        return {"status": "FAIL", "reason": f"receipt count {receipt_count} != evidence {gcp['truncated_count']}"}
    g, r = tset(gcp), tset(ref)
    if g != r:
        return {"status": "FAIL", "reason": "truncated chunk set differs", "only_gcp": [x[0] for x in sorted(set(g) - set(r))],
                "only_reference": [x[0] for x in sorted(set(r) - set(g))]}
    out = {"reference": ref_kind, "truncated": [{"chunk_id": c, "text_sha256": s, "tokens_before_truncation": n} for c, s, n in g]}
    out["status"] = "PASS_WITH_KNOWN_LIMITATION" if g else "PASS"
    return out


def selftest():
    base = json.loads((EV / "truncation" / "local_E011O.json").read_text("utf-8"))
    zero = copy.deepcopy(base); zero["truncated"] = []; zero["truncated_count"] = 0
    other = copy.deepcopy(base); other["truncated"][0]["chunk_id"] = "x" * 64
    extra = copy.deepcopy(base); extra["truncated"].append({"chunk_id": "y" * 64, "text_sha256": "0" * 64, "tokens_before_truncation": 600}); extra["truncated_count"] = 2
    tokch = copy.deepcopy(base); tokch["tokenizer_files_sha256"]["tokenizer.json"] = "1" * 64
    seqch = copy.deepcopy(base); seqch["max_seq_length"] = 256
    side = copy.deepcopy(base); side["truncation_side"] = "left"
    tcount = copy.deepcopy(base); tcount["truncated"][0]["tokens_before_truncation"] += 1
    parent = json.loads((EV / "truncation" / "gcp_E000_nhm6k.json").read_text("utf-8"))
    child = json.loads((EV / "truncation" / "gcp_E002R.json").read_text("utf-8"))
    cases = {
        "zero_truncation": (truncation_equivalence("dense", zero, zero, 0), "PASS"),
        "matching_historical_truncation": (truncation_equivalence("dense", base, base, 1), "PASS_WITH_KNOWN_LIMITATION"),
        "same_count_other_identity": (truncation_equivalence("dense", other, base, 1), "FAIL"),
        "unexpected_additional_truncation": (truncation_equivalence("dense", extra, base, 2), "FAIL"),
        "changed_token_count": (truncation_equivalence("dense", tcount, base, 1), "FAIL"),
        "changed_tokenizer": (truncation_equivalence("dense", tokch, base, 1), "FAIL"),
        "changed_max_seq": (truncation_equivalence("dense", seqch, base, 1), "FAIL"),
        "changed_policy_side": (truncation_equivalence("dense", side, base, 1), "FAIL"),
        "receipt_count_mismatch": (truncation_equivalence("dense", base, base, 0), "FAIL"),
        "parent_inherited_exactly": (truncation_equivalence("hybrid_rrf", child, parent, 1, "PARENT"), "PASS_WITH_KNOWN_LIMITATION"),
        "missing_evidence": (truncation_equivalence("dense", None, base, 1), "HOLD"),
        "bm25_not_applicable": (truncation_equivalence("bm25", None, None, None), "NOT_APPLICABLE"),
        "no_reference_config_only": (truncation_equivalence("dense", base, None, 1), "CONFIG_ONLY"),
    }
    res = {k: {"got": v[0]["status"], "want": v[1], "result": "PASS" if v[0]["status"] == v[1] else "FAIL"} for k, v in cases.items()}
    out = {"evaluator": VERSION, "tests": res, "passed": sum(r["result"] == "PASS" for r in res.values()), "total": len(res)}
    (EV / "eval_v1_1").mkdir(parents=True, exist_ok=True)
    (EV / "eval_v1_1" / "SELFTEST.json").write_text(json.dumps(out, indent=1, sort_keys=True), "utf-8")
    print(json.dumps({"passed": out["passed"], "total": out["total"]}))
    return out["passed"] == out["total"]


def load(name):
    p = EV / "truncation" / f"{name}.json"
    return json.loads(p.read_text("utf-8")) if name and p.exists() else None


def reevaluate(batch="B2"):
    assert hashlib.sha256((HERE / "scripts" / "evaluate_exp_gcp.py").read_bytes()).hexdigest() == V1_SHA, "V1 changed"
    summary = {}
    ids, summary_name = BATCHES[batch]
    for eid in ids:
        v1p = EV / "eval" / f"{eid}.json"
        if not v1p.exists():
            continue
        v1 = json.loads(v1p.read_text("utf-8"))
        assert v1["evaluator_sha256"] == V1_SHA
        res = {"evaluator": VERSION, "amends": {"version": "SL26-GEN-EVAL-V1", "sha256": V1_SHA, "result_file": str(v1p.relative_to(HERE)),
               "result_sha256": hashlib.sha256(v1p.read_bytes()).hexdigest()}, "experiment": eid,
               "post_execution_correction": True, "v1_outcome": v1["summary"]}
        checks = dict(v1["integrity"]["checks"])
        if eid in B2:
            mode, g, r, kind, lineage = B2[eid]
            rec = json.loads((EV / "runs" / eid / "exp_receipt.json").read_text("utf-8"))
            te = truncation_equivalence(mode, load(g), load(r), rec["index"].get("truncated_chunks"), kind)
            if lineage:
                lg = load(lineage)
                te["parent_lineage"] = {"evidence": lineage, "truncated": lg["truncated"] if lg else None}
            res["truncation_equivalence"] = te
            checks.pop(REPLACED, None)
            checks["truncation_equivalence"] = te["status"] in GATE_OK
        res["integrity_checks_v1_1"] = checks
        res["integrity_v1_1"] = "PASS" if all(checks.values()) else "FAIL"
        res["replication_v1_1"] = v1["replication"]["status"]  # unchanged by the amendment
        res["outcome_v1_1"] = ("VERIFIED" if res["integrity_v1_1"] == "PASS" and res["replication_v1_1"] == "REPLICATED" else "NOT_VERIFIED")
        if res.get("truncation_equivalence", {}).get("status") == "PASS_WITH_KNOWN_LIMITATION":
            res["outcome_v1_1"] += "_WITH_KNOWN_TRUNCATION_LIMITATION"
        (EV / "eval_v1_1" / f"{eid}.json").write_text(json.dumps(res, indent=1, sort_keys=True), "utf-8")
        summary[eid] = {"v1_integrity": v1["summary"]["integrity"], "v1_1_integrity": res["integrity_v1_1"],
                        "truncation": res.get("truncation_equivalence", {}).get("status", "n/a (replay)"),
                        "replication": res["replication_v1_1"], "outcome_v1_1": res["outcome_v1_1"]}
    (EV / "eval_v1_1" / summary_name).write_text(json.dumps(summary, indent=1, sort_keys=True), "utf-8")
    for k, v in summary.items():
        print(k, json.dumps(v))


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(0 if selftest() else 1)
    reevaluate("B3" if "--b3" in sys.argv else "B2")
