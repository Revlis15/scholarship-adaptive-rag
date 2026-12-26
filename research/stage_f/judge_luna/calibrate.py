"""Controller only. The bridge must create a clean, isolated worker per stdin payload.
No Dev dispatch. No retry or model substitution. Run outside any judge environment.
"""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import sys
import zipfile
sys.path.insert(1,str(Path(__file__).resolve().parents[2]/"stage_c/evaluation"))
from isolated_item import PROMPT, SCHEMA, digest

PACK="bc7292a60b3d61bccfe39de3aa7707d3d6847613983fc87cd928b2c85806cc99"
NAMES=["cal_run1","cal_run2","cal_run3","cal_order_probe"]


def inputs(package):
    if digest(package.read_bytes())!=PACK:
        raise ValueError("package drift")
    with zipfile.ZipFile(package) as archive:
        p=archive.read("JUDGE_PROMPT_V2_1.md")
        s=archive.read("JUDGE_OUTPUT_SCHEMA_V2.json")
        for name in NAMES:
            data=archive.read(name+".jsonl")
            for line in data.splitlines():
                yield name,digest(data),p,s,line


def validate(receipt,p,s,line,seen,versions):
    if receipt["technical_error"] or receipt["exit_code"]!=0:
        raise ValueError("technical interruption, preserve evidence")
    assert receipt["provider"]=="OpenAI" and receipt["model"]=="gpt-6-luna" and receipt["reasoning"]=="medium"
    assert receipt["prompt_sha256"]==digest(p)==PROMPT and receipt["schema_sha256"]==digest(s)==SCHEMA
    assert receipt["input_sha256"]==digest(line)
    assert receipt["request_sha256"]==digest(p+b"\n\n## Item\n"+line)
    assert receipt["started"]<=receipt["ended"]
    versions.add(receipt["cli"])
    assert len(versions)==1
    sid=receipt["session_sha256"]
    if sid:
        assert sid not in seen
        seen.add(sid)
    raw=base64.b64decode(receipt["raw"],validate=True)
    assert digest(raw)==receipt["output_sha256"]
    parsed=json.loads(raw)
    assert parsed["item_id"]==receipt["item_id"]==json.loads(line)["item_id"]
    return parsed


def collect(package,dest,bridge=None):
    if not __debug__:
        raise RuntimeError("assertions required")
    seen,versions=set(),set()
    report=[]
    for name,packet_sha,p,s,line in inputs(package):
        iid=json.loads(line)["item_id"]
        folder=dest/"receipts"/name
        folder.mkdir(parents=True,exist_ok=True)
        record=folder/(iid+".json")
        if not record.exists():
            if bridge is None:
                raise ValueError("incomplete calibration")
            body={k:base64.b64encode(v).decode() for k,v in zip(("prompt","schema","line"),(p,s,line))}
            # Reserve before dispatch. An interrupted or failed request requires manual reconciliation.
            with record.open("xb") as out:
                r=subprocess.run([str(bridge.resolve())],input=json.dumps(body).encode(),stdout=subprocess.PIPE)
                out.write(r.stdout)
            if r.returncode:
                raise RuntimeError("bridge stopped")
        rec=json.loads(record.read_bytes())
        obj=validate(rec,p,s,line,seen,versions)
        report.append((name,packet_sha,record,obj))
    assert len(report)==140
    return report


def score(package,dest):
    from audit import E,key,integrity,sha,calibration
    integrity()
    calibration()
    import stagec_judge_schema as schema
    report=collect(package,dest)
    result=dest/"scored"
    result.mkdir(exist_ok=False)
    receipts=[]
    for name in NAMES:
        with (result/(name+".judgments.jsonl")).open("xb") as f:
            for batch,packet_sha,path,obj in report:
                if batch!=name:
                    continue
                f.write(json.dumps(obj,ensure_ascii=False).encode()+b"\n")
                receipts.append(dict(packet=batch,packet_sha256=packet_sha,item_id=obj["item_id"],
                    receipt_sha256=sha(path),schema_errors=schema.check(obj)))
    (result/"JUDGE_RUN_RECORD_codex.json").write_bytes(json.dumps(receipts,indent=2).encode())
    target=result/"CALIBRATION_RESULT_codex.json"
    subprocess.run([sys.executable,"-B",str(E/"scripts/stagec_eval_calibration.py"),str(result),
                    str(key),str(target),"codex"],check=True)
    x=json.loads(target.read_bytes())
    files=sorted(p for p in dest.rglob("*") if p.is_file())
    (dest/"SHA256SUMS.txt").write_bytes("".join(sha(p)+"  "+p.relative_to(dest).as_posix()+"\n" for p in files).encode())
    if any(r["schema_errors"] for r in receipts) or x["order_probe"]["problems"] or any(v["problems"] for v in x["files"].values()):
        raise SystemExit("invalid or incomplete evidence, no release")
    if x["status"]!="PASS_TECHNICAL_CHECK":
        raise SystemExit("stop Codex evaluation")


if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("mode",choices=("run","score","check","export"))
    a.add_argument("package",type=Path)
    a.add_argument("dest",type=Path)
    a.add_argument("--bridge",type=Path)
    args=a.parse_args()
    if not __debug__:
        a.error("requires assertions")
    if args.mode=="run":
        if not args.bridge or not args.bridge.is_file():
            a.error("provide approved isolated bridge")
        collect(args.package,args.dest,args.bridge)
    elif args.mode=="export":
        if not __debug__:
            raise RuntimeError("assertions required")
        jobs=args.dest/"jobs"
        jobs.mkdir(parents=True,exist_ok=False)
        for name,packet_sha,p,s,line in inputs(args.package):
            (jobs/name).mkdir(exist_ok=True)
            (args.dest/"receipts"/name).mkdir(parents=True,exist_ok=True)
            body={k:base64.b64encode(v).decode() for k,v in zip(("prompt","schema","line"),(p,s,line))}
            (jobs/name/(json.loads(line)["item_id"]+".json")).write_bytes(json.dumps(body).encode())
    elif args.mode=="check":
        print("verified inputs",len(list(inputs(args.package))))
    else:
        score(args.package,args.dest)
