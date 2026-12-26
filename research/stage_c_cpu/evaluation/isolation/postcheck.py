"""Offline postflight, including raw-to-scored lineage. Never calls a judge."""
import base64
from collections import Counter
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import bridge as b
import audit
import stagec_judge_schema as schema
from audit import read, rows, sha

def manifest(f):
    paths=set()
    for line in f.read_text("utf8").splitlines():
        h,k=line.split("  ",1)
        assert k not in paths and sha(f.parent/k)==h,k
        paths.add(k)
    return len(paths)


def verify():
    if Path.cwd()!=b.ROOT:
        raise RuntimeError("run from stage_c/evaluation")
    dst=b.DEST
    assert manifest(b.ROOT/"SHA256SUMS.txt")==22
    seal=dst/"SHA256SUMS.txt"
    n=manifest(seal)
    assert n==995 and sha(seal)=="f92e68d8dd02ba7819488000f67dd0b7f28c5147624b757a9f326f6ff4d72577"
    audit.integrity()
    counts=audit.inspect_packets()
    assert b.status()==dict(completed=140,missing=[],review=[])
    record=read(dst/"scored/JUDGE_RUN_RECORD_codex.json")
    assert len(record)==140
    outputs={k:iter(rows(dst/"scored"/(k+".judgments.jsonl"))) for k in b.c.NAMES}
    sessions=set()
    versions=set()
    usage=Counter()
    batch=Counter()
    previous=None
    gates=[]
    events=dst/"bridge_events"
    assert len(list(events.glob("*/*/*/started.json")))==len(list(events.glob("*/*/*/worker.stdout")))==140
    for row,(name,packet,p,s,line) in zip(record,b.c.inputs(b.PACKAGE),strict=True):
        iid=json.loads(line)["item_id"]
        path=dst/"receipts"/name/(iid+".json")
        original,=(events/name/iid).glob("*/worker.stdout")
        assert original.read_bytes()==path.read_bytes()
        r=read(path)
        parsed=b.c.validate(r,p,s,line,sessions,versions)
        assert not schema.check(parsed) and next(outputs[name])==parsed
        assert not row['schema_errors'] and row['packet']==name and row['item_id']==iid
        assert row['receipt_sha256']==sha(path) and row['packet_sha256']==packet
        assert len(parsed["rationale"].split())<=60
        assert sorted(x["index"] for x in parsed["required_claims"])==list(range(1,len(json.loads(line)["gold_required_claims"])+1))
        gate=read(original.parent/"gate.json")
        assert gate["ready"] and gate["chatgpt"] and gate["limits"]["planType"]=="team"
        assert gate["limits"]["exact_model_listed"] and gate["caps"]==0
        assert not gate["direct_egress"] and not gate["unapproved_connect"] and not gate["host_socket"]
        assert gate["config_sha256"]==sha(HERE/"judge.toml")
        if previous:
            assert previous<=r["started"]
        else:
            start=r["started"]
        previous=r["ended"]
        gates.append(gate["limits"])
        batch[name]+=1
        usage.update(r["usage"])
    assert len(sessions)==140 and versions=={"codex-cli 0.179.0"}
    assert all(next(q,None) is None for q in outputs.values())
    assert list(batch.values())==[40,40,40,20]
    result=dst/"scored/CALIBRATION_RESULT_codex.json"
    scores=read(result)
    assert all(not x["problems"] for x in scores["files"].values()) and not scores["order_probe"]["problems"]
    assert scores["status"]=="PASS_TECHNICAL_CHECK"
    packages=read(Path("FREEZE_INTEGRITY.json"))["packages"]
    for role in ("claude_dev","codex_dev"):
        assert audit.package(role,audit.dev+audit.repeat)==packages[role]
    return dict(status="STAGE_C_DUAL_JUDGE_READY_FOR_INDEPENDENT_EVALUATION",
        scientific_status="PROVISIONAL_NOT_HUMAN_VALIDATED",judge="Codex",cli=next(iter(versions)),
        configured_model="gpt-6.3-astra",reasoning="medium",serving_snapshot="UNVERIFIED",
        first_utc=start,last_utc=previous,unique_sessions=len(sessions),records=batch,provider_usage=usage,
        first_job_gate=gates[0],last_job_gate=gates[-1],post_gate=read(HERE/"guest_auth_post.json")["limits"],
        result={k:scores[k] for k in ("status","detected_per_run","critical_misses","stability","field_stability","order_probe","missed")},
        failed_schema=0,missing=0,worker_errors=0,controller_interruption_recovered=1,additional_judgments=0,
        scored_sha256=sha(result),verified_files=n,calibration_manifest_sha256=sha(seal),
        dev_packets={role:packages[role]["sha256"] for role in ("claude_dev","codex_dev")},
        dev_items_per_judge=counts["dev"]+counts["repeat"],dev_executed=False,
        D_Qwen="proposed equal weights A-D, owner confirmation pending before analysis")


if __name__=="__main__":
    summary=verify()
    out=HERE/"JUDGE_CALIBRATION_SUMMARY.json"
    if out.exists():
        assert read(out)==summary
    else:
        b.save(out,summary)
    print(summary["status"],summary["unique_sessions"],summary["provider_usage"])
