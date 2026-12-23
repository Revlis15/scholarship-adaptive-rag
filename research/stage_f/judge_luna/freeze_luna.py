"""Decides and freezes the Luna replacement. Written while calibration was running, before any calibration score was read.
Quota rule: compare Codex token use and the rise of the 5-hour and weekly percentages over the same 140 items with the Sol run.
Benefit = the 5-hour rise is smaller than Sol's 33 points with no window reset inside the run. Percentages are whole-account, so they are an upper bound for the judge."""
import datetime, json, os, sys
from pathlib import Path
H = Path(__file__).resolve().parent; ROOT = H.parents[1]/"stage_c/evaluation"; os.chdir(ROOT); sys.path.insert(0, str(H))
import bridge as b, postcheck as pc
assert b.HERE == H and b.DEST == H/"inbox/cal_luna"
read, sha = pc.read, pc.sha
def put(p, o):
    if p.exists(): assert read(p) == o, p
    else: b.save(p, o)
g = H/"guest_auth_post.json"
if not g.exists(): b.save(g, dict(b.check("auth"), time=b.now()))
s = json.loads(json.dumps(pc.verify())); put(H/"JUDGE_CALIBRATION_SUMMARY.json", s)
sol = read(ROOT/"sol/JUDGE_CALIBRATION_SUMMARY.json"); iso = datetime.datetime.fromisoformat
def use(x, post):
    a, z = x["first_job_gate"], x[post]; r = {k: z[k]["usedPercent"]-a[k]["usedPercent"] for k in ("primary", "secondary")}
    return dict(seconds=round((iso(x["last_utc"])-iso(x["first_utc"])).total_seconds()), tokens=x["provider_usage"], rise_5h=r["primary"], rise_week=r["secondary"], same_windows=all(abs(z[k]["resetsAt"]-a[k]["resetsAt"]) < 120 for k in ("primary", "secondary")))
u = {"luna": use(s, "post_gate"), "sol": use(sol, "post_gate")}; r = s["result"]
gates = dict(identity=s["configured_model"] == "gpt-6-luna" and s["reasoning"] == "medium", isolation=read(H/"canary_release.json")["fingerprint"] == b.fingerprint(), calibration=r["status"] == "PASS_TECHNICAL_CHECK",
             no_critical=not r["critical_misses"], quota_benefit=u["luna"]["same_windows"] and u["luna"]["rise_5h"] < u["sol"]["rise_5h"])
dec = "REPLACE_SOL" if all(gates.values()) else "KEEP_SOL"
put(H/"LUNA_FREEZE.json", dict(decision=dec, gates=gates, model="gpt-6-luna", reasoning="medium", cli=s["cli"], config=sha(H/"judge.toml"), worker=sha(H/"isolated_item.py"), summary=sha(H/"JUDGE_CALIBRATION_SUMMARY.json"), calibration=sha(b.DEST/"SHA256SUMS.txt"), usage=u))
print(dec, gates); print(json.dumps(u, indent=1)); print(json.dumps(r))
