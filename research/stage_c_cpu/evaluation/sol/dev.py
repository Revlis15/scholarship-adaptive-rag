"""Trusted Windows-only Dev controller. No external input or selectable model."""
import base64
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid
import zipfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import bridge as b
import audit
from audit import sha,read
import seal
import postcheck

ROOT=b.ROOT
DEST=ROOT/"inbox/dev_sol"
PKG=ROOT/"packages/codex_dev.zip"
HASH="0d4c22d2a1526b55c92df31e33036ec95a9a97a2363efd5e2f2dba91491b7d43"
STATUS=ROOT/"coordination/CLAUDE_DEV_STATUS.json"
MODEL="gpt-6.2-sol"
CONFIG="ade556094e17d4b18d7a4b2ba61612cf9f19732d5ca5fd8fc50fd57beeb498f4"
digest=lambda data:hashlib.sha256(data).hexdigest()
encode=lambda obj:json.dumps(obj,ensure_ascii=False,sort_keys=True).encode()


def persist(path,data):
    """Durable no-clobber publish on NTFS. A conflicting record is never replaced."""
    if path.exists():
        if path.read_bytes()!=data:
            raise ValueError("record drift")
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(uuid.uuid4().hex+".tmp")
    with tmp.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.link(tmp,path)
    tmp.unlink()


def queue():
    assert sha(PKG)==HASH
    packets=audit.dev+audit.repeat
    assert len(audit.dev)==15 and len(audit.repeat)==2
    assert audit.package("codex_dev",packets)["sha256"]==HASH
    with zipfile.ZipFile(PKG) as z:
        p,s=(z.read(x.name) for x in (audit.prompt,audit.schema))
        assert digest(p)==b.c.PROMPT and digest(s)==b.c.SCHEMA
        jobs=[(f.stem,digest(z.read(f.name)),p,s,line) for f in packets for line in z.read(f.name).splitlines()]
    assert len(jobs)==395 and sum(x[0].startswith("dev_") for x in jobs)==365
    return jobs


def fingerprint():
    assert sha(HERE/"judge.toml")==CONFIG
    fp=b.fingerprint()
    assert read(HERE/"canary_release.json")["fingerprint"]==fp
    return fp|{f:sha(HERE/f) for f in ("dev.py","seal.py","postcheck.py","analysis.py")}|{"dev":HASH}


def probe():
    proof=b.probe()
    assert proof["fingerprint"]==b.fingerprint()
    for r in [proof["first"],proof["second"]]:
        assert r["config_sha256"]==CONFIG and r["preview_no_host_context"] and r["caps"]==0
        assert not (r["direct_egress"] or r["unapproved_connect"] or r["host_socket"])
    proof["dev_fingerprint"]=fingerprint()
    b.save(HERE/"dev_canary.json",proof)


def claude():
    if not STATUS.is_file():
        raise SystemExit("WAITING_FOR_CLAUDE_SEAL: status absent")
    status=read(STATUS)
    if status.get("status") not in ("SEALED","CLAUDE_DEV_COMPLETED_AND_SEALED","STAGE_C_CLAUDE_DEV_COMPLETED_AND_SEALED"):
        raise SystemExit("WAITING_FOR_CLAUDE_SEAL: incomplete or unknown status")
    assert status["completed"]==status["expected"]==395 and status["seal_verified"] is True
    assert status["model"]["id"]=="claude-sonnet-5-5" and status["model"]["reasoning"]=="medium"
    src=ROOT/"claude_sonnet"
    assert sha(src/"CLAUDE_MODEL_CONFIGURATION_AMENDMENT.md")=="093054590771c632c23176f3b488af639bf8220bde9acdfd74310fabba572c10"
    assert sha(src/"seal_sonnet.py")=="2edee1529b7b48ce60342bc8f771d27fc8531e8bbd4b9036a6ace52de322d05a"
    result=read(src/"calibration/CALIBRATION_RESULT_claude_sonnet.json")
    assert result["status"]=="PASS_TECHNICAL_CHECK" and not result["order_probe"]["problems"]
    assert not any(v["problems"] for v in result["files"].values())
    folder=(ROOT/"inbox/claude").resolve()
    assert folder.is_relative_to(ROOT) and not folder.is_relative_to(DEST)
    manifest=folder/"SEALED_SHA256SUMS.txt"
    expected=status.get("seal_sha256",sha(manifest))
    assert sha(manifest)==expected
    assert len(seal.accept(folder,"claude"))==395 and sha(manifest)==expected
    return folder,expected


def release():
    proof=read(HERE/"dev_canary.json")
    assert proof["positive_controls"]==14 and proof["second"]["prior_markers_absent"]==3
    assert proof["dev_fingerprint"]==fingerprint()
    summary=read(HERE/"JUDGE_CALIBRATION_SUMMARY.json")
    assert summary==postcheck.verify() and summary["result"]["status"]=="PASS_TECHNICAL_CHECK"
    assert summary["configured_model"]==MODEL
    pin=read(HERE/"SOL_FREEZE.json")
    assert pin==dict(config=CONFIG,model=MODEL,reasoning="medium",calibration=sha(b.DEST/"SHA256SUMS.txt"),
                     summary=sha(HERE/"JUDGE_CALIBRATION_SUMMARY.json"),worker=sha(HERE/"isolated_item.py"))
    folder,h=claude()
    return folder,dict(claude=h,freeze=sha(HERE/"SOL_FREEZE.json"),fingerprint=fingerprint(),status=sha(STATUS))


def reserve(folder,request):
    """Atomic attempt directory. Ambiguous dispatches require manual reconciliation."""
    folder.mkdir(parents=True,exist_ok=True)
    persist(folder/"request.sha256",digest(request).encode())
    raw=folder/"worker.stdout"
    if raw.exists():
        return False
    (folder/"reserved").mkdir()
    return True


def collect_one(index,job,lock,attempt):
    name,packet,p,s,line=job
    request=encode({k:base64.b64encode(v).decode() for k,v in zip(("prompt","schema","line"),(p,s,line))})
    folder=DEST/"events"/f"{index:03d}"/str(attempt)
    raw=folder/"worker.stdout"
    if not raw.exists():
        gate=b.check("auth")
        b.save(DEST/"gates"/(uuid.uuid4().hex+".json"),dict(gate,time=b.now(),index=index))
        if not gate["ready"]:
            raise SystemExit(75)
        assert gate["config_sha256"]==CONFIG and gate["limits"]["medium_supported"]
        assert fingerprint()==lock["fingerprint"] and sha(PKG)==HASH
        assert sha(STATUS)==lock["status"] and sha(HERE/"SOL_FREEZE.json")==lock["freeze"]
        assert sha((ROOT/"inbox/claude")/"SEALED_SHA256SUMS.txt")==lock["claude"]
        assert queue()[index]==job
        if reserve(folder,request):
            b.save(folder/"reserved/start.json",dict(time=b.now(),packet=packet,input=digest(line)))
            proc=b.fresh("run",request)
            if proc.stdout:
                persist(raw,proc.stdout)
            b.save(folder/"exit.json",dict(time=b.now(),code=proc.returncode,stderr_sha=digest(proc.stderr)))
            if proc.returncode==75 and not proc.stdout and b"AUTH_MODEL_OR_LIMIT_STOP" in proc.stderr:
                (folder/"reserved").rename(folder/uuid.uuid4().hex)
                (folder/"exit.json").rename(folder/(uuid.uuid4().hex+".stop"))
                raise SystemExit(75)
            if proc.returncode:
                raise RuntimeError("worker stopped, reconcile")
    assert not reserve(folder,request)
    if (folder/"exit.json").exists():
        assert read(folder/"exit.json")["code"]==0
    return read(raw)


def execute():
    folder,lock=release()
    jobs=queue()
    persist(DEST/"release.json",encode(lock))
    (DEST/"gates").mkdir(exist_ok=True)
    seen={read(f)["session_sha256"] for f in b.DEST.glob("receipts/*/*.json")}
    versions={"codex-cli 0.179.0"}
    outputs={}
    for i,job in enumerate(jobs):
        name,packet,p,s,line=job
        for attempt in range(2):
            r=collect_one(i,job,lock,attempt)
            assert r["session_sha256"]
            try:
                obj=b.c.validate(r,p,s,line,seen,versions)
                bad=seal.validator.check(obj) or sorted(c["index"] for c in obj["required_claims"])!=list(range(1,len(json.loads(line)["gold_required_claims"])+1))
            except json.JSONDecodeError:
                bad=True
            if not bad:
                break
            persist(DEST/"events"/f"{i:03d}"/str(attempt)/"failure",b"JUDGE_FAILURE")
        else:
            raise SystemExit("two invalid judgments, preserve NA for protocol review")
        persist(DEST/"parsed"/f"{i:03d}.json",encode(obj))
        outputs.setdefault(name,[]).append((obj,r,packet))
    assert release()==(folder,lock)
    target=DEST/"packets"
    for name,items in outputs.items():
        data=b"".join(encode(obj)+b"\n" for obj,_,_ in items)
        persist(target/(name+".judgments.jsonl"),data)
        usage=Counter()
        for _,r,_ in items:
            usage.update(r["usage"] or {})
        rec=dict(provider="codex",model=MODEL,reasoning="medium",cli_version=items[0][1]["cli"],
                 contexts=[r["session_sha256"] for _,r,_ in items],usage=usage,run_id=name,
                 started=items[0][1]["started"],ended=items[-1][1]["ended"],technical_error=None,
                 confirmed_prompt=seal.CONFIRM,prompt_sha256=b.c.PROMPT,schema_sha256=b.c.SCHEMA,
                 packet_sha256=items[0][2],output_sha256=digest(data),count=len(items))
        persist(target/(name+".receipt.json"),encode(rec))
    seal.accept(target,"codex",not (target/"SEALED_SHA256SUMS.txt").exists())
    assert release()==(folder,lock)
    import analysis
    persist(DEST/"analysis.json",encode(analysis.analyze(folder,target)))


if __name__=="__main__":
    if Path.cwd()!=ROOT or not __debug__ or os.name!="nt":
        raise SystemExit("use Windows evaluation directory with assertions")
    if sys.argv[1:]==["probe"]:
        probe()
    elif sys.argv[1:]==["run"]:
        execute()
    else:
        raise SystemExit("probe or run")
