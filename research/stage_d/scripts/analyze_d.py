"""Stage D analysis with the frozen GAS scorer and the frozen Sol analysis helpers. Refuses to run without both seals and the frozen rule.
Usage: analyze_d.py | analyze_d.py selftest (synthetic numbers only)"""
import json, os, sys
from pathlib import Path
from statistics import mean
sys.path.insert(0, str(Path(__file__).resolve().parent))
D = Path(__file__).resolve().parents[1]; ROOT = D.parent/"stage_c/evaluation"; os.chdir(ROOT)
import audit_d as Q
sys.path.insert(0, str(ROOT/"sol"))
import analysis as F
A = Q.A; gas = F.gas; ARMS = ("C00", "C01", "C11"); CON = (("C01", "C00"), ("C11", "C00"), ("C11", "C01"))
RULE = "5acfeacc326f8a9c11d9f639d406480f3026e4fe9ecb82b921804166d269210d"

def decide(son, sol, gates):
    """son/sol: {'C01-C00': (lo, hi), ...}. Frozen owner-approved rule, 23/12/2026."""
    ok = [a for a in ("C01", "C11") if son[a+"-C00"][0] > 0 and not sol[a+"-C00"][1] < 0]
    blocked = [a for a in ok if not gates[a]]; ok = [a for a in ok if gates[a]]
    pick = "C00" if not ok else ok[0] if len(ok) == 1 else ("C11" if son["C11-C01"][0] > 0 else "C01")
    return dict(eligible=ok, blocked_by_gate=blocked, selected="UNRESOLVED_OWNER_REVIEW" if blocked else pick)

def selftest():
    z = (-.1, .1); up = (.01, .2); dn = (-.2, -.01); g = dict(C01=True, C11=True)
    f = lambda a, b, c, sa=z, sb=z, g=g: decide({"C01-C00": a, "C11-C00": b, "C11-C01": c}, {"C01-C00": sa, "C11-C00": sb, "C11-C01": z}, g)["selected"]
    assert [f(z, z, z), f(up, z, z), f(z, up, up), f(up, up, z), f(up, up, up), f(up, up, dn), f(up, z, z, dn), f(z, up, z, z, dn), f((0, .2), z, z), f(up, z, z, g=dict(C01=False, C11=True))] \
        == ["C00", "C01", "C11", "C01", "C11", "C01", "C00", "C00", "C00", "UNRESOLVED_OWNER_REVIEW"]
    r = F.paired([1, 1, 0, .5]*10, [0, 1, 0, 0]*10); assert abs(r["absolute"]-.375) < 1e-12 and r["n_pairs"] == 40; print("selftest ok")

def main():
    assert A.sha(D/"STAGE_D_SELECTION_RULE_FREEZE.md") == RULE
    sd = {"sonnet": Q.seal(D/"evaluation/inbox/sonnet", "claude"), "sol": Q.seal(D/"evaluation/inbox/sol/packets", "codex")}
    assert A.sha(ROOT/"inbox/claude/SEALED_SHA256SUMS.txt") == "c0fe5fbd94ee2de399e1217a756adf30b8f77c3287fd02cdec4b5d09cb82bf84"
    assert A.sha(ROOT/"inbox/dev_sol/packets/SEALED_SHA256SUMS.txt") == "b6ec4304e2f8842a08fb682c0364756aa4ef2d5e8b46c01189af70f485629d4c"
    old = {}
    for k, f in (("sonnet", ROOT/"inbox/claude"), ("sol", ROOT/"inbox/dev_sol/packets")):
        for l in (f/"SEALED_SHA256SUMS.txt").read_text().splitlines(): h, n = l.split("  ", 1); assert A.sha(f/n) == h
        old[k] = {y["item_id"]: y for p in f.glob("dev_packet_*.judgments.jsonl") for y in A.rows(p)}
    M = A.rows(D/"evaluation/TREATMENT_MAPPING_SEALED.jsonl"); ids = {(m["config"], m["qid"]): m["item_id"] for m in M}
    items = {x["item_id"]: x for p in Q.main+A.dev for x in A.rows(p)}; qs = sorted(q for a, q in ids if a == "C00"); assert len(qs) == 73
    j0 = {("C00", r["qid"]): r for r in A.rows(A.H/"full/j000/G010B.j000.jsonl")} | {(a, r["qid"]): r for a in ("C01", "C11") for r in A.rows(D/f"evaluation/j000/{a}.j000.jsonl")}
    pack = {a: {r["qid"]: r for r in A.rows(D/f"contexts/{a}.packing.jsonl")} for a in ARMS}; rep = [x["item_id"] for p in Q.repeat for x in A.rows(p)]; inv = {v: k for k, v in ids.items()}
    def judged(k, a, q): i = ids.get((a, q)); return None if i is None else old[k][i] if a == "C00" else sd[k][0].get(("main", i))
    def score(k, a, q, j): r = j0[a, q]; return gas.score_item(r["gold_answer_kind"], len(items[ids[a, q]]["gold_required_claims"]) if (a, q) in ids else 0, r["generation_failure"], j, F.schema.check)
    res, series, ci = {"rule_sha256": RULE, "seals": {k: v[1] for k, v in sd.items()}, "rationale_over_60_words": {k: v[2] for k, v in sd.items()}}, {}, {}
    for k in sd:
        arms = {}; vals = {}
        for a in ARMS:
            v = vals[a] = [score(k, a, q, judged(k, a, q)) for q in qs]; series[k, a] = [x["gas"] for x in v]
            arms[a] = dict(metrics=gas.aggregate(v), intervals=F.intervals(v), context_sufficiency={s: sum(x.get("context_sufficiency") == s for x in v) for s in {x.get("context_sufficiency") for x in v}},
                spearman_evidence_tokens_gas=F.spearman([(pack[a][q]["evidence_tokens"], g) for q, g in zip(qs, series[k, a])]))
        con = {f"{a}-{b}": F.paired(series[k, a], series[k, b]) for a, b in CON}; ci[k] = {n: c["paired_bootstrap_95"] for n, c in con.items()}
        kinds = {t: {a: mean(x["gas"] for x in vals[a] if x["answer_kind"] == t) for a in ARMS} for t in sorted({x["answer_kind"] for x in vals["C00"]})}
        sec = {f"{a}-{b}": {m: F.paired([x.get(m) for x in vals[a]], [x.get(m) for x in vals[b]]) for m in ("correctness", "completeness", "faithfulness", "citation_support_precision")} for a, b in CON}
        dif = {a: [] for a in ARMS}
        for i in rep: a, q = inv[i]; x, y = score(k, a, q, judged(k, a, q))["gas"], score(k, a, q, sd[k][0]["repeat", i])["gas"]; dif[a].append(y-x)
        res[k] = dict(arms=arms, contrasts=con, by_kind=kinds, secondary_contrasts=sec, repeat={a: dict(n=len(v), mean_abs=mean(map(abs, v)), mean_signed=mean(v), max_abs=max(map(abs, v))) for a, v in dif.items()},
                      repeat_dimensions=F.dimensions([(judged(k, *inv[i]), sd[k][0]["repeat", i]) for i in rep]))
    res["agreement"] = {a: F.dimensions([(judged("sonnet", a, q), judged("sol", a, q)) for q in qs]) for a in ARMS}
    res["agreement"]["all"] = F.dimensions([(judged("sonnet", a, q), judged("sol", a, q)) for a in ARMS for q in qs])
    res["sonnet_minus_sol"] = {a: F.paired(series["sonnet", a], series["sol", a]) for a in ARMS}
    cov = A.read(D/"evaluation/READ_COVERAGE.json"); gates = {}
    for a in ("C01", "C11"):
        gates[a] = dict(Q1=A.read(D/"evaluation/GENERATION_SUMMARY.json")[a]["main"]["n"] == 73, Q2=all(None not in series[k, a]+series[k, "C00"] for k in sd),
                        Q3=not any(j0[a, q]["generation_failure"] or j0[a, q].get("citation_valid") is False for q in qs), Q4=cov["gaps"] == 0)
    res["gates"] = gates; res["decision"] = decide(ci["sonnet"], ci["sol"], {a: all(g.values()) for a, g in gates.items()})
    (D/"evaluation/ANALYSIS.json").open("x", encoding="utf8").write(json.dumps(res, indent=1, ensure_ascii=False)); print(json.dumps(res["decision"]))
if __name__ == "__main__": selftest() if sys.argv[1:] == ["selftest"] else main()
