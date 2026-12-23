"""Power, workload, quota, runtime and cost for Stage F1, Validation and Final Test. Dev scores only; split sizes come from the published exclusion table, no held-out question is read."""
import json, math
from pathlib import Path
from random import Random
from statistics import mean, stdev
F = Path(__file__).resolve().parents[1]; E = F.parent/"stage_e"; J = lambda p: json.loads(p.read_text("utf8"))
G = J(E/"evaluation/GAS_BY_QUESTION.json"); r = J(F/"evaluation/F0_RESULT.json")["routes_primary"]; S = J(E/"evaluation/GENERATION_SUMMARY.json"); ids = sorted(r); g = lambda k: [G[k][q] for q in ids]
pol = lambda j: [(G[f"{j}:C01:stage_d"] if r[q] else G[f"{j}:C00:stage_c"])[q] for q in ids]; sub = lambda a, b: [x-y for x, y in zip(a, b)]
D = {"G024-C00 sonnet": sub(g("sonnet:G024:stage_e"), g("sonnet:C00:stage_e")), "G024-C00 sol": sub(g("sol:G024:stage_e"), g("sol:C00:stage_e")), "selective-C00 sonnet": sub(pol("sonnet"), g("sonnet:C00:stage_c")), "selective-C01 sonnet": sub(pol("sonnet"), g("sonnet:C01:stage_d")), "C01-C00 sonnet": sub(g("sonnet:C01:stage_d"), g("sonnet:C00:stage_c")), "C01-C00 sol": sub(g("sol:C01:stage_d"), g("sol:C00:stage_c"))}
N = dict(validation=30, test=36, pooled=66, dev=73); out = dict(power={})
for k, d in D.items():
    s = stdev(d); out["power"][k] = dict(mean=mean(d), sd=s, share_nonzero=mean(x != 0 for x in d), half_width_95={n: 1.96*s/math.sqrt(m) for n, m in N.items()}, detectable_80pct={n: 2.802*s/math.sqrt(m) for n, m in N.items()}, n_for_noninferiority_80pct={str(e): math.ceil((2.486*s/e)**2) for e in (.03, .05, .1)})
Phi = lambda z: .5*(1+math.erf(z/math.sqrt(2)))
out["noninferiority_power_if_equal_margin_005"] = {k: {n: Phi(.05/(stdev(D[k])/math.sqrt(m))-1.645) for n, m in N.items()} for k in ("G024-C00 sonnet", "selective-C01 sonnet")}
def six(p, n): return 1-sum(math.comb(n, i)*p**i*(1-p)**(n-i) for i in range(6))
out["chance_of_6_or_more_differing_questions"] = {k: {n: six(mean(x != 0 for x in D[k]), m) for n, m in N.items() if n != "dev"} for k in ("G024-C00 sonnet", "selective-C00 sonnet")}  # an exact two-sided sign-flip test cannot reach 0.05 with fewer than 6
sec = S["G024"]["main"]["wall_s"]/73; rep = S["G024"]["repeat"]["wall_s"]; RATE = .65291352+150*.11/730; BOOT, LOAD, ONLINE = 230, 175, 240  # boot+image, stage+load of vLLM, load of embedder+reranker+second image
RR, DE = 19.83, .245  # seconds/question measured in the B-R2 job on 8 vCPU: rerank, dense
gen = lambda n: BOOT+LOAD+n*sec+rep; onl = lambda n, r: ONLINE+(3+r)*RR+n*DE
P = {"F1 (Dev, one VM)": dict(gen=73, rep=10, judge=166, t=gen(73)+onl(83, 36)), "V001 (30, two VMs)": dict(gen=90, rep=10, judge=100, t=gen(90)+BOOT+onl(90, 60)), "T900 (36, two VMs)": dict(gen=108, rep=10, judge=118, t=gen(108)+BOOT+onl(108, 72))}  # V/T counts are upper bounds: adaptive and always modes both rerank
for k, p in P.items():
    j = p["judge"]; out[k] = dict(new_generations=p["gen"], repeats=p["rep"], judgments_per_judge=j, vm_hours=round(p["t"]/3600, 2), usd_estimate=round(p["t"]/3600*RATE+.03, 2), usd_x1_5=round(1.5*p["t"]/3600*RATE+.03, 2), sol_hours=round(j*18.7/3600, 2), sol_week_points=round(j/31.7, 1), sol_5h_points=round(j/5.06, 0), sonnet_minutes_2_workers=round(math.ceil(j/25)*150/2/60, 0), sonnet_session_points=round(j/25*2.3, 0))
(F/"SIZING_FG.json").write_text(json.dumps(out, indent=1), "utf8"); print(json.dumps(out, indent=1))
