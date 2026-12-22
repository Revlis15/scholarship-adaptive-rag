"""Audit an immutable prefix of the blinded queue without displaying scores or text."""
import sys,json,base64,datetime
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path('sol').resolve()))
from dev import b,seal,queue,read,sha,encode,digest,release,DEST,CONFIG,HERE
assert __debug__
folder,lock=release()
assert lock==read(DEST/"release.json")
jobs=queue()
parsed=sorted((DEST/"parsed").glob("*.json"))
assert [x.name for x in parsed]==[f"{i:03d}.json" for i in range(len(parsed))]
usage=Counter()
seen={read(x)["session_sha256"] for x in b.DEST.glob("receipts/*/*.json")}
versions={"codex-cli 0.179.0"}
gates=sorted([read(f) for f in (DEST/"gates").glob("*.json")],key=lambda g:g["time"])
allowed={g["index"] for g in gates if g["ready"] and g["config_sha256"]==CONFIG and g["limits"]["planType"]=="team" and g["limits"]["medium_supported"]}
start=end=None
attempts=0
for i,path in enumerate(parsed):
    name,packet,p,s,line=jobs[i]
    req=encode({k:base64.b64encode(v).decode() for k,v in zip(("prompt","schema","line"),(p,s,line))})
    assert i in allowed
    for attempt in [0,1]:
        f=DEST/"events"/f"{i:03d}"/str(attempt)
        assert (f/"request.sha256").read_text()==digest(req)
        assert read(f/"reserved/start.json")["packet"]==packet
        rec=read(f/"worker.stdout")
        assert rec["session_sha256"] and (not end or rec["started"]>=end)
        start=start or rec["started"]
        end=rec["ended"]
        attempts+=1
        usage.update(rec["usage"] or {})
        try:
            obj=b.c.validate(rec,p,s,line,seen,versions)
            invalid=seal.validator.check(obj) or sorted(c["index"] for c in obj["required_claims"])!=list(range(1,len(json.loads(line)["gold_required_claims"])+1))
        except json.JSONDecodeError:
            invalid=True
        assert bool(invalid)==(f/"failure").exists()
        if not invalid:
            assert obj==read(path)
            break
    else: raise RuntimeError("missing valid receipt")
assert len(seen)==140+attempts
n=len(parsed)
elapsed=(datetime.datetime.fromisoformat(end)-datetime.datetime.fromisoformat(start)).total_seconds() if n else 0
summary=dict(completed=n,main=min(n,365),repeat=max(n-365,0),remaining=395-n,attempts=attempts,
             first=start,last=end,seconds=elapsed,usage=usage,gate=gates[-1]["limits"],
             last_gate_ready=gates[-1]["ready"],checked=b.now(),claude=lock["claude"])
if n==395:
    target=DEST/"packets"
    sol=seal.accept(target,"codex")
    sonnet=seal.accept(folder,"claude")
    assert set(sol)==set(sonnet) and len(sol)==395
    for path,(name,_,_,_,line) in zip(parsed,jobs,strict=True):
        key=("repeat" if name.startswith("repeat_") else "main",json.loads(line)["item_id"])
        assert sol[key]==read(path)
    summary["sol"]=sha(target/"SEALED_SHA256SUMS.txt")
    assert len(list((DEST/"events").glob("*/*/worker.stdout")))==attempts
print(json.dumps(summary))
if sys.argv[1:]==["save"]:
    b.save(Path("final_c")/f"verified_{n:03d}.json",summary)
