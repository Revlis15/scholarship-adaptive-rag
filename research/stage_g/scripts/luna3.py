"""SL26-RP1-STAGE-G-LUNA3-V1. Aggregation of three independent Luna judgments per item. Frozen before the Validation split is opened.
Official Luna GAS = median of the three per-judgment GAS values. Labels and components are never merged before scoring."""
import json
from collections import Counter
from statistics import mean, median, pstdev
PASSES = 3
FIELDS = ("abstention", "context_sufficiency", "conflict_handling", "vietnamese_usability")
def majority(v):
    """Reported only, never scored. Two of three identical = majority; otherwise NO_MAJORITY."""
    k, n = Counter(v).most_common(1)[0]; return k if n >= 2 else "NO_MAJORITY"
def aggregate(passes, contexts, inputs, gas):
    """passes = 3 dicts {item: judgment or None (technical failure after the one allowed retry)}; contexts = 3 dicts {item: session hash}; inputs = 3 dicts {item: sha256 of the item sent};
    gas(item, judgment) -> float or None. Returns {item: record}. An item without three valid values has no official value; no fourth judgment is requested."""
    assert len(passes) == len(contexts) == len(inputs) == PASSES and all(set(x) == set(passes[0]) for x in (*passes, *contexts, *inputs)); s = [c[i] for c in contexts for i in c]
    assert all(s) and len(s) == len(set(s)), "session reused"
    out = {}
    for i in passes[0]:
        assert len({x[i] for x in inputs}) == 1, ("different input", i); js = [p[i] for p in passes]; g = [None if j is None else gas(i, j) for j in js]; ok = None not in g
        out[i] = dict(gas=g, official=median(g) if ok else None, first=g[0], mean=mean(g) if ok else None, spread=max(g)-min(g) if ok else None, sd=pstdev(g) if ok else None, valid=sum(x is not None for x in g),
            components=[None if j is None else [dict(index=c["index"], status=c["status"], supported_by_context=c["supported_by_context"]) for c in j["required_claims"]] for j in js],
            categorical={f: dict(votes=[j[f] for j in js], majority=majority([j[f] for j in js])) for f in FIELDS} if None not in js else None)
    return out
def report(agg, abstain_items, sonnet):
    """Descriptive reliability. sonnet = {item: gas}."""
    v = {i: r for i, r in agg.items() if r["official"] is not None}; n = len(v); eq = lambda f: sum(f(r) for r in v.values()); dis = [i for i, r in v.items() if len(set(r["categorical"]["abstention"]["votes"])) > 1]; both = [i for i in v if sonnet.get(i) is not None]
    c = lambda k: dict(n=len(both), equal=sum(abs(v[i][k]-sonnet[i]) < 1e-9 for i in both), mean_abs=mean(abs(v[i][k]-sonnet[i]) for i in both)) if both else None
    return dict(items=len(agg), official=n, missing=len(agg)-n, all_three_equal=eq(lambda r: r["spread"] < 1e-9), pairwise_equal={f"{a+1}-{b+1}": eq(lambda r: abs(r["gas"][a]-r["gas"][b]) < 1e-9) for a, b in ((0, 1), (0, 2), (1, 2))}, mean_range=mean(r["spread"] for r in v.values()), mean_sd=mean(r["sd"] for r in v.values()),
        abstention_disagreement=dict(abstain_items=sum(i in abstain_items for i in dis), other_items=sum(i not in abstain_items for i in dis)), majority={f: dict(Counter(str(r["categorical"][f]["majority"]) for r in v.values())) for f in FIELDS}, sonnet_vs_median=c("official"), sonnet_vs_first=c("first"))
def test():
    j = lambda st, ab="not_abstained", u=2: dict(required_claims=[dict(index=i+1, status=s, supported_by_context=True) for i, s in enumerate(st)], abstention=ab, context_sufficiency="sufficient", conflict_handling="n/a", vietnamese_usability=u)
    W = dict(correct=1., partial=.5); g = lambda i, x: float(x["abstention"] == "appropriate") if i == "abs" else mean(W.get(c["status"], 0.) for c in x["required_claims"])
    p = [dict(a=j(["correct", "missing"]), abs=j([], "appropriate", 0), z=j(["correct"])), dict(a=j(["missing", "correct"]), abs=j([], "inappropriate", 1), z=j(["partial"])), dict(a=j(["missing", "missing"]), abs=j([], "appropriate", 2), z=None)]
    ctx = [{i: f"{k}{i}" for i in p[0]} for k in range(3)]; inp = [{i: i for i in p[0]}]*3; r = aggregate(p, ctx, inp, g)
    assert r["a"]["official"] == .5 and r["a"]["first"] == .5 and abs(r["a"]["mean"]-1/3) < 1e-12 and r["a"]["spread"] == .5  # a per-component median would give 0: both claims are missing in two of three passes
    assert r["abs"]["official"] == 1. and r["abs"]["categorical"]["abstention"]["majority"] == "appropriate" and r["abs"]["categorical"]["vietnamese_usability"]["majority"] == "NO_MAJORITY"
    assert r["z"]["official"] is None and r["z"]["valid"] == 2 and r["z"]["first"] == 1.
    import itertools
    for q in itertools.permutations(range(3)): assert {i: x["official"] for i, x in aggregate([p[k] for k in q], [ctx[k] for k in q], inp, g).items()} == {i: x["official"] for i, x in r.items()}  # order of the passes is irrelevant
    for bad in (dict(contexts=[ctx[0], ctx[0], ctx[2]]), dict(inputs=[inp[0], inp[0], dict(inp[0], a="other")]), dict(passes=p[:2])):
        try: aggregate(**(dict(passes=p, contexts=ctx, inputs=inp, gas=g) | bad))
        except AssertionError: continue
        raise SystemExit("not rejected")
    d = report(r, {"abs"}, dict(a=.5, abs=0., z=1.)); assert d["official"] == 2 and d["missing"] == 1 and d["all_three_equal"] == 0 and d["abstention_disagreement"] == dict(abstain_items=1, other_items=0) and d["sonnet_vs_median"]["equal"] == 1; print("luna3 tests ok")
if __name__ == "__main__": test()
