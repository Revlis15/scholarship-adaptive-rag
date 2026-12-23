"""F0 offline replay under F0_PROTOCOL_FREEZE.md.  f0_replay.py test | f0_replay.py run (refuses before the Stage E freeze)"""
import hashlib, json, os, sys
from pathlib import Path
from statistics import mean
F = Path(__file__).resolve().parents[1]; R = F.parent; sys.path[:0] = [str(F/"scripts"), str(R/"stage_c/execution/scripts")]
import router as W
import stagec_gas as gas
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest(); L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]
RERANK_S = 19.8; SIGNALS = ("margin12", "margin15", "top1", "docs5")

def replay(ids, sig, cheap, strong, fold, budget, others=None):
    """cheap/strong: Sonnet GAS used for fitting and evaluation. others: {name: (cheap, strong)} scored on the same routes."""
    route, cuts = W.cross_fit(ids, sig, cheap, strong, budget, fold); mix = lambda a, b: [y if e else x for x, y, e in zip(a, b, route, strict=True)]
    def report(a, b):
        p = mix(a, b); one = lambda q: {k: v for k, v in gas.paired(p, q).items() if k != "classification"}
        return dict(policy=mean(p), always_c00=mean(a), always_c01=mean(b), vs_c00=one(a), vs_c01=one(b), random_same_rate=W.random_routing(ids, route, a, b, fold))
    n = sum(route); return dict(thresholds=cuts, reranked=n, rerank_rate=n/len(ids), est_rerank_seconds_per_question=RERANK_S*n/len(ids), fit=report(cheap, strong), **{k: report(*v) for k, v in (others or {}).items()}), route

def main():
    z = R/"stage_e/STAGE_E_RESEARCH_FREEZE.sha256"; assert z.exists(), "Best Fixed is not frozen yet"
    for l in z.read_text("utf8").splitlines(): h, n = l.split("  ", 1); assert sha(R/"stage_e"/n) == h, n
    for l in (F/"SHA256SUMS_F0_FREEZE.txt").read_text("utf8").splitlines(): h, n = l.split("  ", 1); assert sha(F/n) == h, n
    G = json.loads((R/"stage_e/evaluation/GAS_BY_QUESTION.json").read_bytes()); rank = {r["qid"]: r for r in L(R/"evidence/main/rankings.jsonl")}; ids = sorted(rank); assert len(ids) == 73
    sg = {q: W.dense_signals(rank[q]["chunk_top50"]) for q in ids}; fold = W.folds(ids); g = lambda k: [G[k][q] for q in ids]
    D = (g("sonnet:C00:stage_c"), g("sonnet:C01:stage_d")); S = (g("sol:C00:stage_c"), g("sol:C01:stage_d")); E = (g("sonnet:C00:stage_e"), D[1]); ES = (g("sol:C00:stage_e"), S[1])
    out = dict(status="PROVISIONAL_NOT_HUMAN_VALIDATED, exploratory, offline replay", protocol=sha(F/"F0_PROTOCOL_FREEZE.md"), folds=fold); routes = {}
    for name, sig, budget, base, oth in [("primary", "margin12", .5, D, {"sol": S}), ("sensitivity_c00_stage_e", "margin12", .5, E, {"sol": ES}), ("no_budget", "margin12", 1., D, {"sol": S})]+[(f"descriptive_{s}", s, .5, D, {"sol": S}) for s in SIGNALS[1:]]:
        out[name], routes[name] = replay(ids, [sg[q][sig] for q in ids], *base, fold, budget, oth)
    out["routes_equal_primary_vs_sensitivity"] = sum(a == b for a, b in zip(routes["primary"], routes["sensitivity_c00_stage_e"])); out["routes_primary"] = dict(zip(ids, routes["primary"]))
    (F/"evaluation").mkdir(exist_ok=True); (F/"evaluation/F0_RESULT.json").open("x").write(json.dumps(out, indent=1)); print({k: (v["rerank_rate"], v["fit"]["policy"]) for k, v in out.items() if isinstance(v, dict) and "fit" in v})

def test():
    from random import Random
    W.test(); r = Random(3); ids = [f"q{i:02}" for i in range(73)]; s = [r.random() for _ in ids]; a = [float(x > .4) for x in s]; b = [.9 if x <= .4 else .5 for x in s]
    o, route = replay(ids, s, a, b, W.folds(ids), .5, {"sol": (a, a)}); assert o["fit"]["policy"] > max(o["fit"]["always_c00"], o["fit"]["always_c01"]) and o["sol"]["vs_c00"]["absolute"] == 0 and o["reranked"] == sum(route)
    if not (R/"stage_e/STAGE_E_RESEARCH_FREEZE.sha256").exists():
        try: main()
        except AssertionError as e: assert "not frozen" in str(e)
        else: raise SystemExit("gate missing")
    print("f0 tests ok")
if __name__ == "__main__": test() if sys.argv[1:] == ["test"] else main()
