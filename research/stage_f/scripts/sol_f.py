"""Stage F Sol run: versioned entry point on the frozen Stage C Sol bridge. One fresh isolated context per item, sequential, exact resume.
Commands: check | run | seal"""
import base64, json, os, sys, uuid
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
D = Path(__file__).resolve().parents[1]; ROOT = D.parent/"stage_c/evaluation"; os.chdir(ROOT)
import audit_f as Q
sys.path.insert(0, str(ROOT/"sol"))
import dev as d, stagec_judge_schema as V
b, sha, read, persist, encode, digest = d.b, d.sha, d.read, d.persist, d.encode, d.digest
DEST = D/"evaluation/inbox/sol"; SON = D/"evaluation/inbox/sonnet"
def fp():
    f = b.fingerprint(); assert sha(d.HERE/"judge.toml") == d.CONFIG and read(d.HERE/"canary_release.json")["fingerprint"] == f
    return f | {"sol_f.py": sha(Path(__file__)), "audit_f.py": sha(Path(Q.__file__)), "packets": sha(D/"evaluation/PACKETS_MANIFEST.json")}
def release():
    """Sonnet seal first. Only its hash is used here, never sent to a worker."""
    s = read(d.HERE/"JUDGE_CALIBRATION_SUMMARY.json"); assert s["result"]["status"] == "PASS_TECHNICAL_CHECK" and s["configured_model"] == d.MODEL
    pin = read(d.HERE/"SOL_FREEZE.json"); assert pin["config"] == d.CONFIG and pin["worker"] == sha(d.HERE/"isolated_item.py")
    return dict(sonnet=Q.seal(SON, "claude")[1], freeze=sha(d.HERE/"SOL_FREEZE.json"), fingerprint=fp())
def queue():
    p, s = Q.A.prompt.read_bytes(), Q.A.schema.read_bytes()
    return [(f.stem, sha(f), p, s, line) for f in Q.main+Q.repeat for line in f.read_bytes().splitlines()]
def collect(i, job, lock, attempt):
    name, packet, p, s, line = job; req = encode({k: base64.b64encode(v).decode() for k, v in zip(("prompt", "schema", "line"), (p, s, line))})
    folder = DEST/"events"/f"{i:03d}"/str(attempt); raw = folder/"worker.stdout"
    if not raw.exists():
        gate = b.check("auth"); (DEST/"gates").mkdir(parents=True, exist_ok=True); b.save(DEST/"gates"/(uuid.uuid4().hex+".json"), dict(gate, time=b.now(), index=i))
        if not gate["ready"]: print("QUOTA_OR_AUTH_STOP at", i, json.dumps(gate.get("limits"))); raise SystemExit(75)
        assert gate["config_sha256"] == d.CONFIG and gate["limits"]["medium_supported"] and fp() == lock["fingerprint"] and sha(SON/"SEALED_SHA256SUMS.txt") == lock["sonnet"]
        if d.reserve(folder, req):
            b.save(folder/"reserved/start.json", dict(time=b.now(), packet=packet, input=digest(line))); r = b.fresh("run", req)
            if r.stdout: persist(raw, r.stdout)
            b.save(folder/"exit.json", dict(time=b.now(), code=r.returncode, stderr_sha=digest(r.stderr)))
            if r.returncode == 75 and not r.stdout and b"AUTH_MODEL_OR_LIMIT_STOP" in r.stderr:
                (folder/"reserved").rename(folder/uuid.uuid4().hex); (folder/"exit.json").rename(folder/(uuid.uuid4().hex+".stop")); print("LIMIT_STOP at", i); raise SystemExit(75)
            if r.returncode: raise RuntimeError(f"worker stopped at {i}, reconcile")
    assert not d.reserve(folder, req)
    if (folder/"exit.json").exists(): assert read(folder/"exit.json")["code"] == 0
    return read(raw)
def run():
    Q.check(); lock = release(); jobs = queue(); persist(DEST/"release.json", encode(lock)); out = {}
    seen = {read(f)["session_sha256"] for f in b.DEST.glob("receipts/*/*.json")} | {read(f)["session_sha256"] for f in (ROOT/"inbox/dev_sol/events").glob("*/*/worker.stdout")} | {read(f)["session_sha256"] for f in (D.parent/"stage_d/evaluation/inbox/sol/events").glob("*/*/worker.stdout")} | {read(f)["session_sha256"] for f in (D.parent/"stage_e/evaluation/inbox/sol/events").glob("*/*/worker.stdout")}
    import time; stop = time.time()+float(sys.argv[2]) if len(sys.argv) > 2 else float("inf")
    for i, job in enumerate(jobs):
        if time.time() > stop and not (DEST/"events"/f"{i:03d}").exists(): print("PAUSED before", i); return  # soft stop between items only
        name, packet, p, s, line = job; n = len(json.loads(line)["gold_required_claims"])
        for attempt in range(2):
            r = collect(i, job, lock, attempt); assert r["session_sha256"]
            try: o = b.c.validate(r, p, s, line, seen, {"codex-cli 0.179.0"}); bad = V.check(o) or sorted(c["index"] for c in o["required_claims"]) != list(range(1, n+1))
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
        persist(DEST/"packets"/(name+".receipt.json"), encode(dict(provider="codex", model=d.MODEL, reasoning="medium", cli_version=xs[0][1]["cli"], contexts=[r["session_sha256"] for _, r, _ in xs], usage=u,
            run_id=name, started=xs[0][1]["started"], ended=xs[-1][1]["ended"], technical_error=None, confirmed_prompt=d.seal.CONFIRM, prompt_sha256=b.c.PROMPT, schema_sha256=b.c.SCHEMA, packet_sha256=xs[0][2], output_sha256=digest(data), count=len(xs))))
    print("COMPLETE", len(jobs))
if __name__ == "__main__":
    assert __debug__ and os.name == "nt"
    if sys.argv[1] == "check":
        e = b.probe(); b.save(D/f"evaluation/sol_canary.{uuid.uuid4().hex[:8]}.json", e); g = b.check("auth"); print("canary ok", e["positive_controls"], json.dumps(g.get("limits")), "ready", g["ready"], "config ok", g["config_sha256"] == d.CONFIG)
    elif sys.argv[1] == "run": run()
    else: x, h, n = Q.seal(DEST/"packets", "codex", not (DEST/"packets/SEALED_SHA256SUMS.txt").exists()); print("sealed", len(x), h, "rationale>60:", n)
