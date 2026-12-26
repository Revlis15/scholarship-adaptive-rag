"""Trusted Windows controller bridge, bound to the verified calibration queue."""
import base64
from contextlib import ExitStack
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]/"stage_c/evaluation"
DEST=HERE/"inbox/cal_luna"
PACKAGE=ROOT/"packages/codex_calibration.zip"
sys.path[:0]=[str(HERE),str(ROOT)]
import calibrate as c

if not __debug__:
    raise SystemExit("requires assertions")
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
CLI_SHA="edfc602904a8b44824d8741ee1c38574ba880734157e17181de72aa56deac316"


def fingerprint():
    paths=[HERE/"isolated_item.py",HERE/"calibrate.py",HERE/"LUNA_AMENDMENT.md",*(HERE/n for n in
           ("linux.py","check.py","judge.toml","bridge.cmd","bridge.py"))]
    assert sha(paths[0])=="38f94bfe3829fe63d4c54ec88498a815d55a325733e6a52bf522ddd86c936e3a"
    assert sha(paths[1])=="9669111395066b239a9f4eb390b6098af1527884a483321ca229472d6d2913cc"
    assert sha(PACKAGE)==c.PACK
    return {p.name:sha(p) for p in paths}|{"linux_cli":CLI_SHA,"package":c.PACK}


def fresh(mode,data=b""):
    args=[r"C:\Windows\System32\wsl.exe","-d","Ubuntu-24.04","--exec","/usr/bin/python3","-I","-B",
          "../../stage_f/judge_luna/linux.py",mode]
    env={k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR","USERPROFILE","LOCALAPPDATA","TEMP","TMP")}
    return subprocess.run(args,input=data,cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=780)


def check(mode,data=b""):
    proc=fresh(mode,data)
    if proc.returncode:
        if mode in ("first","second"):
            print(proc.stderr.decode(errors="replace")[-650:],file=sys.stderr)
        raise RuntimeError(f"{mode} failed, exit {proc.returncode}")
    return json.loads(proc.stdout)


def wslpath(p):
    p=p.resolve()
    return "/mnt/"+p.drive[0].lower()+"/"+p.as_posix()[3:]


def probe():
    ws=ROOT.parents[5]
    assert (ws/"ScholarLens-StageA-Remediation").is_dir()
    with ExitStack() as stack:
        paths={}
        for label in ("repo","answer_key","treatment_map","claude","prior_codex","logs","models","metrics",
                      "cost","inbox","prior_job","shared_folder","windows_home"):
            folder={"repo":ws/"ScholarLens-StageA-Remediation","inbox":DEST,"shared_folder":ws,"windows_home":Path(tempfile.gettempdir())}.get(label,HERE)
            f=stack.enter_context(tempfile.NamedTemporaryFile(dir=folder,prefix="sl26_probe_",delete=True,delete_on_close=False))
            f.write(os.urandom(32))
            f.close()
            paths[label]=wslpath(Path(f.name))
        # Positive control on actual markers outside the namespace. No protected file is opened.
        code="import json,sys,pathlib; print(sum(len(pathlib.Path(p).read_bytes())==32 for k,p in json.load(sys.stdin).items()))"
        data=json.dumps(paths).encode()
        n=int(subprocess.check_output(["wsl.exe","-d","Ubuntu-24.04","--exec","/usr/bin/python3","-I","-B","-c",code],input=data))
        assert n==13,n
        a=check("first",data)
        b=check("second",data)
    for result in (a,b):
        assert set(result["blocked"])==set(paths)|{"linux_home"}
        assert result["prior_markers_absent"]==3
    assert a["markers_written"]==3 and not b["markers_written"]
    return dict(time=now(),fingerprint=fingerprint(),positive_controls=n+1,first=a,second=b)


def status(dest=DEST):
    seen,versions=set(),set()
    pending=[]
    blocked=[]
    done=[]
    for name,_,p,s,line in c.inputs(PACKAGE):
        iid=json.loads(line)["item_id"]
        path=dest/"receipts"/name/(iid+".json")
        if not path.exists():
            pending.append(name+"/"+iid)
            continue
        try:
            c.validate(json.loads(path.read_bytes()),p,s,line,seen,versions)
            done.append(name+"/"+iid)
        except (ValueError,KeyError,AssertionError,TypeError):
            blocked.append(name+"/"+iid)
    return dict(completed=len(done),missing=pending,review=blocked)


def validate_next(body,dest=DEST):
    req=json.loads(body)
    if set(req)!={"prompt","schema","line"}:
        raise ValueError("invalid envelope")
    actual=tuple(base64.b64decode(req[k],validate=True) for k in ("prompt","schema","line"))
    seen,versions=set(),set()
    for name,_,p,s,line in c.inputs(PACKAGE):
        iid=json.loads(line)["item_id"]
        path=dest/"receipts"/name/(iid+".json")
        if not path.exists() or path.stat().st_size==0:
            if actual!=(p,s,line) or not path.is_file():
                raise ValueError("not the reserved next calibration item")
            return name,iid
        c.validate(json.loads(path.read_bytes()),p,s,line,seen,versions)
    raise ValueError("complete")


def save(path,obj):
    with path.open("xb") as f:
        f.write(json.dumps(obj,indent=2).encode())


def dispatch():
    body=sys.stdin.buffer.read(1024*1024+1)
    if len(body)>1024*1024:
        raise ValueError("multiple or oversized payload")
    name,iid=validate_next(body)
    evidence=json.loads((HERE/"canary_release.json").read_bytes())
    assert evidence["fingerprint"]==fingerprint()
    assert evidence["positive_controls"]==14 and evidence["second"]["prior_markers_absent"]==3
    ledger=DEST/"bridge_events"/name/iid
    ledger.mkdir(parents=True,exist_ok=True)
    # Single writer, no repeat dispatch if a previous result may have been produced.
    if any(not (x/"not_dispatched.json").is_file() for x in ledger.iterdir()):
        raise RuntimeError("existing attempt requires reconciliation")
    job=ledger/uuid.uuid4().hex
    job.mkdir()
    save(job/"reserved.json",dict(time=now(),sha256=hashlib.sha256(body).hexdigest()))
    # Controller launch requires a successful independent subscription preflight.
    gate=check("auth")
    save(job/"gate.json",gate)
    if not gate["ready"]:
        save(job/"not_dispatched.json",dict(time=now(),reason="auth_model_or_quota"))
        raise SystemExit(75)
    save(job/"started.json",dict(time=now()))
    r=fresh("run",body)
    if r.stdout:
        with (job/"worker.stdout").open("xb") as f:
            f.write(r.stdout)
            f.flush()
            os.fsync(f.fileno())
    save(job/"exit.json",dict(time=now(),code=r.returncode,stderr_sha256=hashlib.sha256(r.stderr).hexdigest()))
    if r.returncode:
        if r.returncode==75 and b"AUTH_MODEL_OR_LIMIT_STOP" in r.stderr:
            save(job/"not_dispatched.json",dict(time=now(),reason="in_guest_gate"))
        raise SystemExit(r.returncode)
    receipt=json.loads(r.stdout)
    assert receipt["item_id"]==iid
    sys.stdout.buffer.write(r.stdout)


if __name__=="__main__":
    command=sys.argv[1:] or ["dispatch"]
    if command==["dispatch"]:
        dispatch()
    elif command==["probe"]:
        evidence=probe()
        save(HERE/"canary_release.json",evidence)
        print("two canary jobs passed",evidence["positive_controls"],"positive controls")
    elif command==["auth"]:
        gate=check("auth")
        print(json.dumps(gate))
        sys.exit(0 if gate["ready"] else 75)
    elif command==["status"]:
        print(json.dumps(status()))
    else:
        raise SystemExit("unknown mode")
