"""Frozen analysis for Stage F1 (Dev, cross-fitted Adaptive) and for V001/T900 (fixed policy). Everything is paired by question inside one judging batch.
analyze_fg.py test | analyze_fg.py f1"""
import json, math, sys
from pathlib import Path
from random import Random
from statistics import mean
F = Path(__file__).resolve().parents[1]; R = F.parent; sys.path[:0] = [str(F/"scripts"), str(R/"stage_c/execution/scripts")]
import router as W
import stagec_gas as gas
B, SEED, MARGIN = 10000, 1103, .05
def paired(a, b): return {k: v for k, v in gas.paired(a, b).items() if k != "classification"}
def boot(d, seed=SEED): r = Random(seed); n = len(d); return sorted(mean(d[r.randrange(n)] for _ in range(n)) for _ in range(B))
def sign_flip(d):
    """Exact two-sided sign-flip p over the non-zero differences (Monte Carlo above 20). Needs at least 6 non-zero pairs to reach 0.05."""
    x = [v for v in d if v]; n = len(x); t = abs(sum(x))-1e-12
    if n == 0: return 1.
    if n <= 20: return sum(abs(sum(v if m >> i & 1 else -v for i, v in enumerate(x))) >= t for m in range(2**n))/2**n
    r = Random(SEED); return (1+sum(abs(sum(v if r.random() < .5 else -v for v in x)) >= t for _ in range(B)))/(B+1)
def holm(p):
    out, top = {}, 0.
    for i, k in enumerate(sorted(p, key=p.get)): top = max(top, min(1., p[k]*(len(p)-i))); out[k] = top
    return out
def contrast(a, b):
    d = [x-y for x, y in zip(a, b, strict=True)]; m = boot(d); return paired(a, b) | dict(nonzero=sum(v != 0 for v in d), sign_flip_p=sign_flip(d), lower_one_sided_95=m[499])
def f1(ids, margin12, weak, strong, sol):
    """weak = always G024, strong = always G024R, Sonnet GAS per question. Returns the locked F1 decision."""
    fold = W.folds(ids); route, cuts = W.cross_fit(ids, margin12, weak, strong, .5, fold); mix = lambda a, b: [y if e else x for x, y, e in zip(a, b, route, strict=True)]
    rep = lambda a, b: dict(adaptive=mean(mix(a, b)), always_g024=mean(a), always_g024r=mean(b), vs_g024=contrast(mix(a, b), a), vs_g024r=contrast(mix(a, b), b), g024r_vs_g024=contrast(b, a), random_same_rate=W.random_routing(ids, route, a, b, fold), oracle_ceiling_label_using=mean(map(max, a, b)))
    s, o = rep(weak, strong), rep(*sol); final = W.fit(margin12, weak, strong, .5); share = mean(v < final for v in margin12); lo, hi = zip(*(x["vs_g024"]["paired_bootstrap_95"] for x in (s, o))); point = [x["vs_g024"]["absolute"] for x in (s, o)]
    if share == 0: st = "NO_ADAPTIVE_POLICY: the rule learned on all Dev questions never reranks"
    elif min(hi) < 0 or max(point) < 0: st = "ADAPTIVE_REJECTED: worse than G024 on Dev"
    elif lo[0] > 0 and hi[1] >= 0: st = "ADAPTIVE_CANDIDATE: Dev support by the primary judge"
    else: st = "ADAPTIVE_CANDIDATE: benefit not established on Dev"
    return dict(status=st, routed=sum(route), out_of_fold_rate=mean(route), fold_thresholds=cuts, final_threshold=final, final_rate_on_dev=share, sonnet=s, sol=o), dict(zip(ids, route))
def held_out(g, rerank_share, primary=(("G024", "C00"), ("ADAPTIVE", "G024"))):
    """g = {judge: {arm: GAS list}}. Superiority with Holm over the primary pairs (Sonnet, sign-flip p); the bootstrap CI and Sol must agree. Non-inferiority is reported only against the pre-approved margin."""
    out = {j: {f"{a}-{b}": contrast(x[a], x[b]) for a, b in dict.fromkeys(primary+(("ADAPTIVE", "C00"),)+((("ADAPTIVE", "G024R"),) if "G024R" in x else ()))} for j, x in g.items()}; names = [f"{a}-{b}" for a, b in primary]; adj = holm({k: out["sonnet"][k]["sign_flip_p"] for k in names})
    ok = {k: adj[k] <= .05 and out["sonnet"][k]["paired_bootstrap_95"][0] > 0 and out["sol"][k]["paired_bootstrap_95"][1] >= 0 for k in names}
    ni = {k: dict(lower_one_sided_95=v["lower_one_sided_95"], margin=-MARGIN, met=v["lower_one_sided_95"] > -MARGIN) for k, v in out["sonnet"].items() if k == "ADAPTIVE-G024R"}
    return dict(contrasts=out, holm_p=adj, superiority_established=ok, noninferiority_secondary=ni, rerank_share=rerank_share, sol_opposes={k: out["sol"][k]["absolute"]*out["sonnet"][k]["absolute"] < 0 for k in names})
def scores(folder, j000, need, packets, seals):
    """GAS per arm and question from sealed judgments: {judge: {arm: {qid: gas}}}"""
    import stagec_judge_schema as V
    L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]; ids = {(m["config"], m["qid"]): m["item_id"] for m in L(folder/"TREATMENT_MAPPING_SEALED.jsonl")}
    return {k: {a: {r["qid"]: gas.score_item(r["gold_answer_kind"], need[r["qid"]], r["generation_failure"], sd.get(("main", ids.get((a, r["qid"])))), V.check)["gas"] for r in rows} for a, rows in j000.items()} for k, sd in seals.items()}
def main_f1():
    import os; os.chdir(R/"stage_c/evaluation"); import audit_f as Q
    for l in (F/"SHA256SUMS_F1_FREEZE_V2.txt").read_text("utf8").splitlines(): h, n = l.split("  ", 1); assert Q.A.sha(F/n) == h, n
    x = {"sonnet": Q.seal(F/"evaluation/inbox/sonnet", "claude"), "sol": Q.seal(F/"evaluation/inbox/sol/packets", "codex")}; cov = Q.A.read(F/"evaluation/READ_COVERAGE.json")["gaps"]; assert cov == 0
    j = {"G024": Q.A.rows(R/"stage_e/evaluation/j000/G024.j000.jsonl"), "G024R": Q.A.rows(F/"evaluation/j000/G024R.j000.jsonl")}; assert not any(r["generation_failure"] or r.get("citation_valid") is False for v in j.values() for r in v)
    its = {y["item_id"]: y for p in Q.main for y in Q.A.rows(p)}; need = {m["qid"]: len(its[m["item_id"]]["gold_required_claims"]) for m in Q.A.rows(F/"evaluation/TREATMENT_MAPPING_SEALED.jsonl")}; g = scores(F/"evaluation", j, need, None, {k: v[0] for k, v in x.items()}); ids = sorted(g["sonnet"]["G024"]); assert len(ids) == 73 and None not in [z for v in g.values() for w in v.values() for z in w.values()]
    m = {r["qid"]: W.dense_signals(r["chunk_top50"])["margin12"] for r in Q.A.rows(R/"evidence/main/rankings.jsonl")}; li = lambda k, a: [g[k][a][q] for q in ids]; res, route = f1(ids, [m[q] for q in ids], li("sonnet", "G024"), li("sonnet", "G024R"), (li("sol", "G024"), li("sol", "G024R")))
    old = json.loads((R/"stage_e/evaluation/GAS_BY_QUESTION.json").read_text("utf8")); res["g024_drift_vs_stage_e"] = {k: paired(li(k, "G024"), [old[f"{k}:G024:stage_e"][q] for q in ids]) for k in g}
    (F/"evaluation/F1_RESULT.json").open("x").write(json.dumps(dict(result="PROVISIONAL_NOT_HUMAN_VALIDATED", seals={k: v[1] for k, v in x.items()}, **res, routes=route), indent=1)); (F/"evaluation/F1_GAS_BY_QUESTION.json").open("x").write(json.dumps(g, indent=1)); print(json.dumps(res))
def test():
    r = Random(3); ids = [f"q{i:02}" for i in range(73)]; m = [r.random() for _ in ids]; a = [float(r.random() < .5) for _ in ids]; good = [1. if v < .4 else x for v, x in zip(m, a)]; bad = [0. if v < .4 else x for v, x in zip(m, a)]
    z, route = f1(ids, m, a, good, (a, good)); assert z["status"].endswith("primary judge") and z["sonnet"]["vs_g024"]["absolute"] > 0 and max(z["out_of_fold_rate"], z["final_rate_on_dev"]) <= .52 and z["sonnet"]["adaptive"] <= z["sonnet"]["oracle_ceiling_label_using"]
    z, _ = f1(ids, m, a, bad, (a, bad)); assert z["status"].startswith("NO_ADAPTIVE") and z["routed"] == 0; z, _ = f1(ids, m, a, a, (a, a)); assert z["status"].startswith("NO_ADAPTIVE")
    z, _ = f1(ids, m, a, good, (a, bad)); assert z["status"].startswith("ADAPTIVE_REJECTED")  # the independent judge contradicts
    assert sign_flip([.5]*5) == .0625 and sign_flip([.5]*6) == .03125 and sign_flip([0.]*9) == 1. and sign_flip([1., -1.]) == 1. and holm(dict(a=.01, b=.04)) == dict(a=.02, b=.04) and holm(dict(a=.03, b=.02)) == dict(a=.04, b=.04)
    c = [0.]*30; up = [1.]*8+[0.]*22; h = held_out({k: dict(C00=c, G024=up, ADAPTIVE=up, G024R=up) for k in ("sonnet", "sol")}, .3); assert h["superiority_established"] == {"G024-C00": True, "ADAPTIVE-G024": False} and h["noninferiority_secondary"]["ADAPTIVE-G024R"]["met"]
    h = held_out(dict(sonnet=dict(C00=c, G024=up, ADAPTIVE=up), sol=dict(C00=up, G024=c, ADAPTIVE=c)), .3); assert not any(h["superiority_established"].values()) and h["sol_opposes"]["G024-C00"] and not h["noninferiority_secondary"]; print("analysis tests ok")
if __name__ == "__main__": test() if sys.argv[1] == "test" else main_f1()
