"""Stage E Sonnet run: the frozen Stage C controller with other packet/evidence paths. Judge command, isolation and retry rules unchanged.
Commands: check | run [--workers N] | seal"""
import hashlib, json, subprocess, sys, types
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
D = Path(__file__).resolve().parents[1]; SRC = D.parent/"stage_c/evaluation/claude_sonnet/controller.py"
raw = SRC.read_bytes(); src = raw.decode("utf8").replace("\r\n", "\n")
for l in (SRC.parent/"SHA256SUMS_CLAUDE_FREEZE.txt").read_text("utf8").splitlines():
    h, n = l.split("  ", 1); assert hashlib.sha256((SRC.parent/n).read_bytes()).hexdigest() == h, n
old = "folder.relative_to(HERE).as_posix()"; assert src.count(old) == 1  # only a path label in the receipt
c = types.ModuleType("controller"); c.__file__ = str(SRC); exec(compile(src.replace(old, "folder.relative_to(EVID).as_posix()"), str(SRC), "exec"), c.__dict__)
import audit_e as Q
c.EVID = D/"evaluation/evidence/sonnet"; OUT = D/"evaluation/inbox/sonnet"
def ready(packets=True):
    if packets: Q.check()
    cal = c.audit.read(SRC.parent/"calibration/CALIBRATION_RESULT_claude_sonnet.json"); assert cal["status"] == "PASS_TECHNICAL_CHECK"
    st = c.audit.read(SRC.parent/"selftest.json"); assert st["passed"] and st["fingerprint"] == c.fingerprint()
if __name__ == "__main__":
    cmd = sys.argv[1]
    try:
        if cmd == "check":
            ready(False); e = c.probe(); c.save(D/f"evaluation/sonnet_canary.{int(c.time.time())}.json", e); g = c.checked("usage")["usage"]
            print("canary ok", e["positive_controls"], json.dumps({k: g.get(k) for k in ("ready", "logged_in", "plan", "session", "week")}))
        elif cmd == "run":
            ready(); can = max((D/"evaluation").glob("sonnet_canary.*.json")); assert c.audit.read(can)["fingerprint"] == c.fingerprint()
            c.Runner("dev", OUT, int(sys.argv[3]) if len(sys.argv) > 3 else 1, 2700).run(Q.main+Q.repeat); print("COMPLETE")
        elif cmd == "seal":
            d, h, n = Q.seal(OUT, "claude", not (OUT/"SEALED_SHA256SUMS.txt").exists()); print("sealed", len(d), h, "rationale>60:", n)
    except c.Stop as e: print("STOP", e); raise SystemExit(75)
