"""Joint Luna run, one independent pass per call: luna_g.py check | run <1|2|3> [seconds] | seal <1|2|3>. The Stage F runner is reused; only folders change.
Each item is a fresh isolated session. No pass reads another pass. Sonnet must be sealed first."""
import json, sys, uuid
import joint_data as D
import luna_f as U
D.point(U.Q); U.D = D.JD; U.SON = D.E/"inbox/sonnet"; dest = lambda k: D.E/f"inbox/luna_pass{k}"; base = U.fp
U.fp = lambda: base() | {"luna_g.py": D.sha(__file__), "joint_data.py": D.sha(D.__file__)}
if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "check": e = U.b.probe(); U.b.save(D.E/f"luna_canary.{uuid.uuid4().hex[:8]}.json", e); g = U.b.check("auth"); print("canary ok", e["positive_controls"], json.dumps(g.get("limits")), "ready", g["ready"], "config ok", g["config_sha256"] == U.CONFIG); raise SystemExit
    k = int(sys.argv[2]); assert k in (1, 2, 3); U.DEST = dest(k)
    if cmd == "run": sys.argv = sys.argv[:2]+sys.argv[3:]; U.run()
    elif cmd == "seal": p = U.DEST/"packets"; x, h, n = U.Q.seal(p, "codex", not (p/"SEALED_SHA256SUMS.txt").exists()); print("pass", k, "sealed", len(x), h, "rationale>60:", n)
