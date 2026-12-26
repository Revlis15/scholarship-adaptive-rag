"""SL26-RESEARCH-RP1-EVAL-V1: offline scientific evaluation of E041R-RP1 (GCP_RESEARCH_RP1, research profile).

Science is the frozen E041R design, imported unchanged from evaluate_e041r_v5 (CK4, sha a698f52f...): strict ranking
integrity (check_rankings: exact 73 QIDs, recursive schema, candidates in the sealed E004M membership, control order and
tie policy, treatment order, same 50 candidates, top-10 = top-50 prefix), e000_metrics (Series A primary nDCG@10 linear,
Series B; Recall@5, MRR@10, nDCG@10), wave1.paired (10 000 resamples, Random(1103), percentile CI95), the same decision
rule, Stage A subsets and the historical E004M replication. Not applied (research profile): the official deployment
binding, publication marker, post-run Cloud Audit Logs gate.

Order: published files (UPLOAD_RECEIPT SHA-256 of every file) -> projection/membership pins -> run receipt/summary ->
check_rankings. Only a complete integrity gate loads the QREL (local, offline; never in the runtime).

Usage: evaluate_research_rp1.py --run <dir with the downloaded execution files> --out <new dir>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PH = HERE.parent.parent
CK4 = PH / "stage_b_r1_e041r_residual_gate_closure_20261215" / "scripts"
for p in (PH, PH / "wave1", CK4, PH / "gcp_stage_a_20261209" / "scripts"):
    sys.path.insert(0, str(p))

import evaluate_e041r_v5 as V5  # noqa: E402  frozen science + strict ranking gate

VERSION = "SL26-RESEARCH-RP1-EVAL-V1"
V5_SHA256 = "a698f52f684606b74046b0ea278af18df4f5b99be75d773d27bd9bd6c9b54c21"
PROJECTION = (PH / "stage_b_r1_gate_closure_20261212/evidence/ra03/dev73_labelfree_v1.jsonl", V5.OFFICIAL["dev_raw_sha256"])
MEMBERSHIP = (PH / "stage_b_r1_e041r_final_corrections_20261213/evidence/membership/e004m_membership_v1.json",
              V5.OFFICIAL["membership_sha256"])
FILES = ("rankings.jsonl", "run_receipt.json", "summary.json", "staging.json", "scope_probes.json")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def gate(run: Path) -> tuple[dict, dict, set, dict]:
    if sha(Path(V5.__file__).read_bytes()) != V5_SHA256:
        V5.fail("identity", "EVALUATOR_V5")
    up = V5.strict_object((run / "UPLOAD_RECEIPT.json").read_bytes(), "upload")
    for name in FILES:
        if name not in up or sha((run / name).read_bytes()) != up[name]["sha256"]:
            V5.fail("publication", "FILE_DIGEST", name)
    proj, mem = PROJECTION[0].read_bytes(), MEMBERSHIP[0].read_bytes()
    if sha(proj) != PROJECTION[1] or sha(mem) != MEMBERSHIP[1]:
        V5.fail("identity", "PROJECTION_OR_MEMBERSHIP_PIN")
    qids = {r["qid"] for r in V5.strict_jsonl(proj, "projection")}
    if len(qids) != 73 or V5.qids_digest(qids) != V5.OFFICIAL["dev_qids_sha256"]:
        V5.fail("projection", "QID_SET")
    chunk_doc = V5.strict_object(mem, "membership")["chunks"]
    summary = V5.strict_object((run / "summary.json").read_bytes(), "summary")
    receipt = V5.strict_object((run / "run_receipt.json").read_bytes(), "receipt")
    probes = V5.strict_object((run / "scope_probes.json").read_bytes(), "probes")
    if summary.get("status") != "PASS" or summary.get("output_integrity") != "PASS" or probes.get("status") != "PASS":
        V5.fail("summary", "STATUS")
    if receipt.get("status") != "COMPLETED" or receipt.get("queries") != 73 or receipt.get("qrel_in_runtime") is not False:
        V5.fail("receipt", "STATUS")
    if (receipt.get("parent") or {}).get("index", {}).get("index_identity") != V5.OFFICIAL["parent_index_identity"]:
        V5.fail("receipt", "PARENT")
    if receipt.get("runtime_query_fields") != ["qid", "question"]:
        V5.fail("receipt", "QUERY_FIELDS")
    rows = V5.check_rankings((run / "rankings.jsonl").read_bytes(), qids, chunk_doc)
    return rows, receipt, qids, {"summary": summary, "probes": probes}


def evaluate(run: Path, qrel_loader=None) -> dict:
    report = {"version": VERSION, "series": "GCP_RESEARCH_RP1", "experiment": "E041R-RP1", "evaluator_v5_sha256": V5_SHA256,
              "spec_sha256": V5.SPEC_SHA256, "lineage": "scientific design of E041R; not official E041R"}
    try:
        rows, receipt, qids, extra = gate(run)
    except V5.IntegrityFailure as e:
        report.update(status="INTEGRITY_FAILURE", boundary=e.boundary, code=e.code, detail=e.detail, qrel_loaded=False)
        return report
    report["integrity"] = {"status": "COMPLETE", "queries": len(rows), "files_verified": list(FILES),
                           "summary_status": extra["summary"]["status"], "scope_probes": extra["probes"]["results"]}
    if qrel_loader is None:
        import evaluate_exp_gcp as G  # frozen Stage A QREL path (offline only)

        def qrel_loader():
            return G.qrels()[0]
    grades = qrel_loader()
    report["qrel_loaded"] = True
    try:
        per = V5.per_query(rows, grades, qids)
        cmp_ = V5.compare(per, 73)
    except V5.IntegrityFailure as e:
        report.update(status="EVALUATION_INTEGRITY_FAILURE", boundary=e.boundary, code=e.code, detail=e.detail)
        return report
    e004m, e004q = V5.historical(*V5.E004M_RANKINGS), V5.historical(*V5.E004Q_RANKINGS)
    prim = cmp_[V5.PRIMARY[0]][V5.PRIMARY[1]]
    per_q = {q: {"control_ndcg10_A": per[q]["control"]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"],
                 "treatment_ndcg10_A": per[q]["treatment"]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"]}
             for q in sorted(per)}
    report.update({
        "status": "EVALUATED", "primary": {"series": V5.PRIMARY[0], "metric": V5.PRIMARY[1], **prim},
        "scientific_outcome": prim["classification"], "secondary": cmp_, "diagnostics": V5.diagnostics(per, rows, grades),
        "subsets": V5.subset_report(per, V5.subsets(e004m, e004q, grades)),
        "historical_replication": V5.replication(rows, e004m), "per_query_primary": per_q,
        "runtime": {k: receipt.get(k) for k in ("pairs", "pairs_truncated", "padded_tokens", "query_loop_wall_seconds",
                                                "rerank_forward_seconds", "padded_tokens_per_forward_second",
                                                "latency_total_ms", "memory", "embedder_load_seconds")},
        "notes": ["Dev only (73); exploratory; no Validation/Test; no Best Fixed selection",
                  "control and treatment come from the same execution on the same 50 candidates per query",
                  "latency/cost belong to GCP_RESEARCH_RP1 (8 vCPU / 16 GiB) and are not compared with other profiles"]})
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    rep = evaluate(a.run)
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "e041r_rp1_evaluation.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str), "utf-8")
    print(json.dumps({"status": rep["status"], "outcome": rep.get("scientific_outcome"), "code": rep.get("code")}))
    return 0 if rep["status"] == "EVALUATED" else 2


if __name__ == "__main__":
    sys.exit(main())
