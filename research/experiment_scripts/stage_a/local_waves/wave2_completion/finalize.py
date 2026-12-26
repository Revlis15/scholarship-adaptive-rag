"""Verify and checkpoint the complete Wave 2 evidence and unsigned Wave 3 package."""

import csv
from hashlib import file_digest
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path[:0]=[str(ROOT),str(ROOT/"wave1")]
from e000_execution import verify_tape
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import AllowlistPayload
from sarag.pipeline.config import PipelineConfig
from summarize import ORDER, paths, read
from wave1 import baseline


def digest(path):
    with path.open("rb") as handle:
        return file_digest(handle,"sha256").hexdigest()


def main():
    e000,frozen=baseline()
    old=verify_tape(ROOT/"wave2_execution","WAVE2_SHA256SUMS.txt",
                    "b73630d61694b25a15925775ba0e419db470928cacbfcf2a70d91a032a44245b")
    directory=HERE/"wave3_unsigned"
    register=read(directory/"PACKAGE_REGISTER.json")
    assert 2<=len(register)<=4
    for spec in register:
        p=directory/spec["experiment"]
        raw=(p/"allowlist-v2.unsigned.json").read_bytes()
        cfg=PipelineConfig.load(p/"pipeline.json")
        payload=AllowlistPayload.model_validate_json(raw)
        assert raw==canonical_json(payload.model_dump(mode="json",by_alias=True))
        assert payload.binding.pipeline_config_hash==cfg.config_hash==spec["pipeline_hash"]
        assert payload.binding.index_id==spec["index_id"] and payload.approval_epoch==7
        assert sha256_hex(raw)==spec["payload_sha256"] and len(payload.entries)==105
        assert digest(p/"manifest.json")==spec["manifest_sha256"]==payload.binding.manifest_sha256
        assert payload.remote_embedding is None and payload.corpus_class=="research"
    with (HERE/"FULL_EXPERIMENT_HISTORY.csv").open(encoding="utf-8",newline="") as handle:
        history=list(csv.DictReader(handle))
    runs=paths()
    assert len(history)==2*len(runs)
    assert {r["experiment"] for r in history}==set(runs)
    report={}
    for eid in ("E001","E004Q"):
        if eid not in runs:
            continue
        path=runs[eid]
        metrics=read(path/"metrics.json")
        idx=read(path/"index.json")
        assert metrics["queries"]==73 and metrics["failed_queries"]==0
        assert metrics["independent_recompute"]=="PASS" and idx["documents"]==105
        assert idx["independent_approver"]["approval_epoch"]==6 and idx["chunks"]==idx["vectors"]
        assert len((path/"rankings.jsonl").read_bytes().splitlines())==73
        report[eid]={"run_id":path.name,"resolution":"VERIFIED","decision":metrics["decision"],"index":idx["binding"]["index_id"]}
    status="PHASE11_WAVE2_COMPLETE_VERIFIED" if set(runs)==set(ORDER) else "PHASE11_WAVE2_COMPLETED_WITH_BLOCKERS"
    workbook=read(HERE/"workbook_verification.json")
    receipt={"status":status,"new_official_experiments":report,"history_experiments":len(runs),"history_series":len(history),
             "wave3_pending_unsigned":register,"wave3_executed":False,"validation_test_run":False,
             "snapshot_id":"SL26-HISTORICAL-EVAL-FROZEN-V1","publication":"PENDING_SEPARATE",
             "metric_protocol":"SL26_DOC_E000_V1","evaluation":"EXTENDED_DEV_73",
             "default_configuration_changed":False,"remote_model_called":False,
             "verified_prior_artifact_counts":{"e000":len(e000),"frozen":len(frozen),"wave2_predecessor":len(old)},
             "workbook":workbook}
    with (HERE/"CHECKPOINT.json").open("xb") as f:
        f.write(canonical_json(receipt))
    items=[p for p in sorted(HERE.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
    tape=HERE/"WAVE2_COMPLETE_SHA256SUMS.txt"
    with tape.open("x",encoding="ascii",newline="\n") as f:
        for p in items:
            f.write(f"{digest(p)}  {p.relative_to(HERE).as_posix()}\n")
    assert len(verify_tape(HERE,tape.name,digest(tape)))==len(items)
    print(status,len(items),digest(tape))


if __name__=="__main__":
    main()
