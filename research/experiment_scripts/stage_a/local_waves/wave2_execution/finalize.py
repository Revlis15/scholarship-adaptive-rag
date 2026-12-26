"""Verify next candidates and write the Wave 2 checkpoint plus file checksum tape."""

from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys

OUT=Path(__file__).resolve().parent
ROOT=OUT.parent
sys.path[:0]=[str(ROOT),str(ROOT/"wave1")]
from sarag.contracts.ids import canonical_json
from sarag.jobs.admission import AllowlistPayload
from sarag.pipeline.config import PipelineConfig
from wave1 import baseline


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def main():
    tape,frozen=baseline()
    checked={}
    for eid in ("E001","E004Q"):
        folder=OUT/"next_unsigned"/eid
        if not folder.is_dir():
            continue
        notes=read(folder/"package.json")
        wire=(folder/"allowlist-v2.unsigned.json").read_bytes()
        approved=AllowlistPayload.model_validate_json(wire)
        assert canonical_json(approved.model_dump(mode="json",by_alias=True))==wire
        assert sha256(wire).hexdigest()==notes["payload_sha256"]
        assert digest(folder/"manifest.json")==approved.binding.manifest_sha256
        c=PipelineConfig.load(folder/"pipeline.json")
        assert c.config_hash==approved.binding.pipeline_config_hash
        assert approved.approval_epoch==6 and approved.remote_embedding is None and len(approved.entries)==105
        checked[eid]={"status":notes["status"],"binding":notes["binding"],"payload_sha256":notes["payload_sha256"]}
    official={}
    failures={}
    for eid in ("E011S","E011O","E004M"):
        items=sorted((OUT/"runs").glob(f"*/{eid}/*/metrics.json"))
        failures[eid]=[x.relative_to(OUT).as_posix() for x in sorted((OUT/"runs").glob(f"*/{eid}/*/failure.json"))]
        if items:
            m=read(items[-1])
            assert m["queries"]==73 and m["failed_queries"]==0 and m["independent_recompute"]=="PASS"
            official[eid]={"run":items[-1].parent.name,"metrics":items[-1].relative_to(OUT).as_posix(),
                           "decision":m["decision"]}
    status="PHASE11_WAVE2_APPROVED_EXPERIMENTS_VERIFIED" if len(official)==3 else "PHASE11_WAVE2_COMPLETED_WITH_BLOCKERS"
    sheet=read(OUT/"workbook_verification.json")
    notes={"status":status,"official":official,"failed_attempts":failures,"pending_unsigned":checked,
           "e000_evidence_files_verified":len(tape),"frozen_files_verified":len(frozen),
           "original_qrel_relations_verified":195,"validation_test_run":False,"workbook":sheet}
    with (OUT/"CHECKPOINT.json").open("xb") as f:
        f.write(canonical_json(notes))
    files=[path for path in sorted(OUT.rglob("*")) if path.is_file() and "__pycache__" not in path.parts]
    output=OUT/"WAVE2_SHA256SUMS.txt"
    with output.open("x",encoding="ascii",newline="\n") as f:
        for path in files:
            f.write(f"{digest(path)}  {path.relative_to(OUT).as_posix()}\n")
    for row in output.read_text(encoding="ascii").splitlines():
        expected,name=row.split("  ",1)
        assert digest(OUT/name)==expected
    print(status,len(files),digest(output))


if __name__=="__main__":
    main()
