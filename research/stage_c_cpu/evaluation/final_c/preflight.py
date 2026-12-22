"""Read-only checks from evaluation. Do not compute Dev scores."""
import base64, json, sys, zipfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path("sol").resolve()))
import dev as d
from dev import sha,read,seal,b,postcheck
import analysis
assert __debug__ and analysis.accept is seal.accept
src=Path("claude_sonnet")
for path in [Path("SHA256SUMS_CODEX_SOL.txt"),src/"SHA256SUMS_CLAUDE_EVIDENCE.txt",src/"SHA256SUMS_CLAUDE_FREEZE.txt"]:
    print(path,postcheck.manifest(path),sha(path))
print("decisions",sha(Path("final_c/DECISIONS.md")))
a=read(src/"calibration/CALIBRATION_RESULT_claude_sonnet.json")
assert a["detected_per_run"]==[40]*3 and not a["critical_misses"] and a["stability"]==1
assert len(d.queue())==395 and sha(Path("packages/claude_dev.zip"))==d.HASH
folder,h=d.claude()
print("Sonnet",h)
# Exercise seal adapter on valid data, then in-memory wrong alias, order and digest.
assert len(analysis.accept(folder,"claude"))==395
for case in ("alias","order","digest"):
    original=Path.read_bytes
    def corrupt(p):
        data=original(p)
        if p.name=="dev_packet_01.receipt.json" and case=="alias":
            return json.dumps(dict(json.loads(data),alias="opus")).encode()
        if p.name=="SEALED_SHA256SUMS.txt" and case=="digest":
            return b"bad"+data
        if p.name=="dev_packet_01.judgments.jsonl" and case=="order":
            return b"\n".join(reversed(data.splitlines()))
        return data
    with patch.object(Path,"read_bytes",corrupt):
        try: analysis.accept(folder,"claude")
        except (AssertionError,ValueError): pass
        else: raise ValueError(case)
print("valid and three invalid seal cases passed")
sessions=set()
count=0
with zipfile.ZipFile("packages/claude_dev.zip") as z:
    for f in d.audit.dev+d.audit.repeat:
        rec=read(folder/(f.stem+".receipt.json"))
        def originals(path):
            rev=read(path/"review.json")
            assert not rev["problems"] and rev["models"]==["claude-sonnet-5-5"]
            sid=rev["session_sha256"]
            assert sid and sid not in sessions
            sessions.add(sid)
            out=base64.b64decode(read(path/"guest_stdout.json")["job"]["output"])
            lines=[x for x in out.splitlines() if x.strip()]
            rows={json.loads(x)["item_id"]:x for x in lines}
            assert len(rows)==len(lines)
            return rows
        rows=originals(src/rec["attempt"])
        ids=[json.loads(x)["item_id"] for x in z.read(f.name).splitlines()]
        missing=set(ids)-set(rows)
        if rec["technical_retry"]:
            assert f.stem=="dev_packet_08" and missing==set(rec["technical_retry"]["items"]) and len(missing)==2
            retry=originals(src/"evidence/dev/dev_packet_08_retry1/attempt_01")
            assert set(retry)==missing and len(rows)==23
            rows.update(retry)
            print("missing only, retried once",sorted(missing))
        assert len(rows)==len(ids)
        for i,line in zip(ids,(folder/(f.stem+".judgments.jsonl")).read_bytes().splitlines(),strict=True):
            assert line==rows[i] or (i in missing and json.loads(line)==json.loads(rows[i]))
            count+=1
assert count==395 and len(sessions)==18
print("raw verified",count,len(sessions))
print("Sol",d.release()[1]["freeze"])
