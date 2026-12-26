"""One shot. Verify current isolation and provider. Never dispatch Dev or retry a judgment."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bridge as b


def recovery(dest):
    """On Windows, rename only an empty controller reservation with proof of no worker dispatch."""
    if os.name!="nt":
        raise RuntimeError("Windows controller required")
    for key in b.status(dest)["review"]:
        folder=dest/"bridge_events"/key
        record=dest/"receipts"/(key+".json")
        jobs=list(folder.iterdir()) if folder.is_dir() else []
        originals=[j/"worker.stdout" for j in jobs if (j/"worker.stdout").exists()]
        if len(originals)==1 and not record.stat().st_size:
            raw=originals[0].read_bytes()
            rec=json.loads(raw)
            batch,iid=key.split("/")
            seq=next(v for v in b.c.inputs(b.PACKAGE) if v[0]==batch and json.loads(v[-1])["item_id"]==iid)
            b.c.validate(rec,*seq[2:],set(),set())
            archive=folder.parent/(folder.name+"."+uuid.uuid4().hex+".empty")
            record.rename(archive)
            with record.open("xb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            assert b.sha(record)==b.sha(originals[0])
            b.save(archive.with_suffix(".restored.json"),dict(time=b.now(),sha256=b.sha(record)))
            print("Recovered original worker receipt without another request",key)
            continue
        if (not jobs or record.stat().st_size or
                any(not (j/"not_dispatched.json").is_file() or (j/"worker.stdout").exists() for j in jobs)):
            raise RuntimeError("preserved ambiguous or nonempty receipt, review "+key)
        record.rename(folder.parent/(folder.name+"."+uuid.uuid4().hex+".empty"))
        print("Archived an empty reservation with positive non-dispatch evidence",key)


def main():
    os.chdir(b.ROOT)
    target=b.DEST/"preflight"/uuid.uuid4().hex
    target.mkdir(parents=True)
    if sys.argv[1:] not in (["verify"],["calibrate"]):
        raise SystemExit("choose verify or calibrate")
    import audit
    audit.integrity()
    audit.calibration()
    audit.inspect_packets()
    assert b.fingerprint()==json.loads((b.HERE/"canary_release.json").read_bytes())["fingerprint"]
    for name,_,p,s,line in b.c.inputs(b.PACKAGE):
        job=b.DEST/"jobs"/name/(json.loads(line)["item_id"]+".json")
        payload=json.loads(job.read_bytes())
        assert set(payload)=={"prompt","schema","line"}
        assert [b.base64.b64decode(payload[k],validate=True) for k in ("prompt","schema","line")]==[p,s,line]
    state=b.status()
    b.save(target/"before.json",state)
    print("Validated",state["completed"],"missing",len(state["missing"]),"review",len(state["review"]))
    evidence=b.probe()
    b.save(target/"canary.json",evidence)
    gate=b.check("auth")
    b.save(target/"auth.json",gate)
    print("Isolated ChatGPT",gate["chatgpt"],"ready",gate["ready"],gate.get("limits"))
    if not gate["ready"]:
        raise SystemExit(75)
    if sys.argv[1]=="verify":
        return
    recovery(b.DEST)
    cmd=[sys.executable,"-B",str(b.HERE/"calibrate.py")]
    args=["packages/codex_calibration.zip",str(b.DEST)]
    try:
        subprocess.run(cmd+["run"]+args+["--bridge",str(b.HERE/"bridge.cmd")],check=True)
    finally:
        state=b.status()
        b.save(target/"after.json",dict(state,time=b.now()))
        print("Validated",state["completed"],"missing",len(state["missing"]),"review",len(state["review"]))
    assert state["completed"]==140 and not state["review"]
    if (b.DEST/"scored").exists():
        raise SystemExit("existing scorer output preserved")
    subprocess.run(cmd+["score"]+args,check=True)


if __name__=="__main__":
    main()
