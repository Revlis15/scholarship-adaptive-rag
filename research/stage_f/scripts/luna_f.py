"""Stage F Luna run. Same isolated bridge, order, retry rule and sealing as the Sol run; only the judge differs. Commands: check | run [seconds] | seal"""
import base64, hashlib, json, os, sys, uuid
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
D = Path(__file__).resolve().parents[1]; ROOT = D.parent/"stage_c/evaluation"; os.chdir(ROOT); LH = D/"judge_luna"
import audit_l as Q
sys.path.insert(0, str(LH))
import bridge as b
assert b.HERE == LH
import stagec_judge_schema as V
MODEL, CLI = "gpt-6-luna", "codex-cli 0.179.0"; sha, read = Q.A.sha, Q.A.read; digest = lambda x: hashlib.sha256(x).hexdigest(); encode = lambda o: json.dumps(o, ensure_ascii=False, sort_keys=True).encode()
DEST = D/"evaluation/inbox/luna"; SON = D/"evaluation/inbox/sonnet"; CONFIG = sha(LH/"judge.toml")
def persist(path, data):
    """Durable create-only publish; a conflicting record is never replaced."""
    if path.exists():
        if path.read_bytes() != data: raise ValueError("record drift")
        return
    path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_name(uuid.uuid4().hex+".tmp")
    with tmp.open("xb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
    os.link(tmp, path); tmp.unlink()
def reserve(folder, request):
    folder.mkdir(parents=True, exist_ok=True); persist(folder/"request.sha256", digest(request).encode())
    if (folder/"worker.stdout").exists(): return False
    (folder/"reserved").mkdir(); return True
def fp():
    f = b.fingerprint(); assert read(LH/"canary_release.json")["fingerprint"] == f
    return f | {"luna_f.py": sha(Path(__file__)), "audit_l.py": sha(Path(Q.__file__)), "packets": sha(D/"evaluation/PACKETS_MANIFEST.json")}
def release():
    """Sonnet seal first. Only its hash is used here, never sent to a worker."""
    pin = read(LH/"LUNA_FREEZE.json"); assert pin["decision"] == "REPLACE_SOL" and pin["config"] == CONFIG and pin["worker"] == sha(LH/"isolated_item.py") and pin["summary"] == sha(LH/"JUDGE_CALIBRATION_SUMMARY.json")
    s = read(LH/"JUDGE_CALIBRATION_SUMMARY.json"); assert s["result"]["status"] == "PASS_TECHNICAL_CHECK" and s["configured_model"] == MODEL
    return dict(sonnet=Q.seal(SON, "claude")[1], freeze=sha(LH/"LUNA_FREEZE.json"), fingerprint=fp())
def queue():
    p, s = Q.A.prompt.read_bytes(), Q.A.schema.read_bytes()
    return [(f.stem, sha(f), p, s, line) for f in Q.main+Q.repeat for line in f.read_bytes().splitlines()]
def collect(i, job, lock, attempt):
    name, packet, p, s, line = job; req = encode({k: base64.b64encode(v).decode() for k, v in zip(("prompt", "schema", "line"), (p, s, line))})
    folder = DEST/"events"/f"{i:03d}"/str(attempt); raw = folder/"worker.stdout"
    if not raw.exists():
        gate = b.check("auth"); (DEST/"gates").mkdir(parents=True, exist_ok=True); b.save(DEST/"gates"/(uuid.uuid4().hex+".json"), dict(gate, time=b.now(), index=i))
        if not gate["ready"]: print("QUOTA_OR_AUTH_STOP at", i, json.dumps(gate.get("limits"))); raise SystemExit(75)
        assert gate["config_sha256"] == CONFIG and gate["limits"]["medium_supported"] and fp() == lock["fingerprint"] and sha(SON/"SEALED_SHA256SUMS.txt") == lock["sonnet"]
        if reserve(folder, req):
            b.save(folder/"reserved/start.json", dict(time=b.now(), packet=packet, input=digest(line))); r = b.fresh("run", req)
            if r.stdout: persist(raw, r.stdout)
            b.save(folder/"exit.json", dict(time=b.now(), code=r.returncode, stderr_sha=digest(r.stderr)))
            if r.returncode == 75 and not r.stdout and b"AUTH_MODEL_OR_LIMIT_STOP" in r.stderr:
                (folder/"reserved").rename(folder/uuid.uuid4().hex); (folder/"exit.json").rename(folder/(uuid.uuid4().hex+".stop")); print("LIMIT_STOP at", i); raise SystemExit(75)
            if r.returncode: raise RuntimeError(f"worker stopped at {i}, reconcile")
    assert not reserve(folder, req)
    if (folder/"exit.json").exists(): assert read(folder/"exit.json")["code"] == 0
    return read(raw)
def run():
    Q.check(); lock = release(); jobs = queue(); persist(DEST/"release.json", encode(lock)); out = {}
    seen = {read(f)["session_sha256"] for f in b.DEST.glob("receipts/*/*.json")}
    import time; stop = time.time()+float(sys.argv[2]) if len(sys.argv) > 2 else float("inf")
    for i, job in enumerate(jobs):
        if time.time() > stop and not (DEST/"events"/f"{i:03d}").exists(): print("PAUSED before", i); return  # soft stop between items only
        name, packet, p, s, line = job; n = len(json.loads(line)["gold_required_claims"])
        for attempt in range(2):
            r = collect(i, job, lock, attempt); assert r["session_sha256"]
            try: o = b.c.validate(r, p, s, line, seen, {CLI}); bad = V.check(o) or sorted(c["index"] for c in o["required_claims"]) != list(range(1, n+1))
            except json.JSONDecodeError: bad = True
            if not bad: break
            persist(DEST/"events"/f"{i:03d}"/str(attempt)/"failure", b"JUDGE_FAILURE")
        else: raise SystemExit("two invalid judgments, preserve NA for protocol review")
        persist(DEST/"parsed"/f"{i:03d}.json", encode(o)); out.setdefault(name, []).append((o, r, packet))
        if (i+1) % 25 == 0: print(b.now(), i+1, "of", len(jobs), flush=True)
    assert release() == lock
    for name, xs in out.items():
        data = b"".join(encode(o)+b"\n" for o, _, _ in xs); persist(DEST/"packets"/(name+".judgments.jsonl"), data); u = Counter()
        for _, r, _ in xs: u.update(r["usage"] or {})
        persist(DEST/"packets"/(name+".receipt.json"), encode(dict(provider="codex", model=MODEL, reasoning="medium", cli_version=xs[0][1]["cli"], contexts=[r["session_sha256"] for _, r, _ in xs], usage=u,
            run_id=name, started=xs[0][1]["started"], ended=xs[-1][1]["ended"], technical_error=None, prompt_sha256=b.c.PROMPT, schema_sha256=b.c.SCHEMA, packet_sha256=xs[0][2], output_sha256=digest(data), count=len(xs))))
    print("COMPLETE", len(jobs))
if __name__ == "__main__":
    assert __debug__ and os.name == "nt"
    if sys.argv[1] == "check":
        e = b.probe(); b.save(D/f"evaluation/luna_canary.{uuid.uuid4().hex[:8]}.json", e); g = b.check("auth"); print("canary ok", e["positive_controls"], json.dumps(g.get("limits")), "ready", g["ready"], "config ok", g["config_sha256"] == CONFIG)
    elif sys.argv[1] == "run": run()
    else: x, h, n = Q.seal(DEST/"packets", "codex", not (DEST/"packets/SEALED_SHA256SUMS.txt").exists()); print("sealed", len(x), h, "rationale>60:", n)
