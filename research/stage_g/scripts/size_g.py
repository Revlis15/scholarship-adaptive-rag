"""Remaining workload for Stage G from F1 measurements (VM log and latency receipt). One judging batch for both splits."""
import json, math
from pathlib import Path
R = Path(__file__).resolve().parents[2]; S = json.loads((R/"stage_f/evaluation/GENERATION_SUMMARY.json").read_text("utf8"))["G024R"]; L = json.loads(next((R/"stage_f/exec/raw/F-ONLINE").glob("receipt.COMPLETE*")).read_text("utf8"))["latency"]
RATE = .65291352+150*.11/730; BOOT, STAGE_O, STAGE_G, LOAD = 95, 64, 127, S["load_s"]+30; g = S["main"]["wall_s"]/73; rep = S["repeat"]["wall_s"]; rr = L["always"]["rerank"]["mean"]; base = L["never"]["total"]["mean"]
out = {}
for k, n in (("V001", 30), ("T900", 36)):
    online = BOOT+STAGE_O+15+(3+2*n)*rr+3*n*(base+1); gen = BOOT+STAGE_G+LOAD+3*n*g+rep; t = online+gen; out[k] = dict(new_generations=3*n, repeats=10, vm_hours=round(t/3600, 2), usd=round(t/3600*RATE+.03, 2), usd_x1_5=round(1.5*t/3600*RATE+.03, 2))  # adaptive reranks at most n questions and adds no prompt
j = 66*3+20; out["one judging batch"] = dict(judgments_per_judge=j, luna_hours=round(j*13.3/3600, 1), luna_5h_points_about=round(j/166*1.5), sonnet_minutes=round(math.ceil(j/25)*140/60/2)); out["total_usd"] = round(sum(out[k]["usd"] for k in ("V001", "T900")), 2); print(json.dumps(out, indent=1)); (R/"stage_g/SIZING_G.json").write_text(json.dumps(out, indent=1), "utf8")
