"""Joint Sonnet run: the Stage F runner on the joint packets. Judge command, isolation and retry rules unchanged. check | run [workers] | seal | coverage"""
import json, runpy, sys
import joint_data as D
import sonnet_f as S
D.point(S.Q); S.D = D.JD; c = S.c; c.EVID = D.E/"evidence/sonnet"; OUT = D.E/"inbox/sonnet"
if __name__ == "__main__":
    cmd = sys.argv[1]
    try:
        if cmd == "check": S.ready(False); e = c.probe(); c.save(D.E/f"sonnet_canary.{int(c.time.time())}.json", e); g = c.checked("usage")["usage"]; print("canary ok", e["positive_controls"], json.dumps({k: g.get(k) for k in ("ready", "logged_in", "plan", "session", "week")}))
        elif cmd == "run": S.ready(); assert c.audit.read(max(D.E.glob("sonnet_canary.*.json")))["fingerprint"] == c.fingerprint(); c.Runner("heldout", OUT, int(sys.argv[2]) if len(sys.argv) > 2 else 1, 2700).run(S.Q.main+S.Q.repeat); print("COMPLETE")
        elif cmd == "seal": d, h, n = S.Q.seal(OUT, "claude", not (OUT/"SEALED_SHA256SUMS.txt").exists()); print("sealed", len(d), h, "rationale>60:", n)
        elif cmd == "coverage": runpy.run_path(str(D.F/"scripts/coverage_f.py"))
    except c.Stop as e: print("STOP", e); raise SystemExit(75)
