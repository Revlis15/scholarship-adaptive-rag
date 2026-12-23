"""Research prototype of the Stage F router. Not part of ScholarLens Public Beta. Every signal uses only the question and first-pass scores."""
import re
from dataclasses import dataclass
from random import Random
from statistics import mean
GRID = tuple(i/10 for i in range(11)); FOLDS, SEED = 5, 1103

def dense_signals(top50):
    c = [x["cosine"] for x in top50]
    return dict(margin12=c[0]-c[1], margin15=c[0]-c[4], top1=c[0], docs5=float(len({x["document_id"] for x in top50[:5]})))
def lexical_signals(question, lexical_ids, dense_ids):
    """A002: identifiers and digits in the question, and agreement of the two first-pass lists. Lower = more reason to escalate."""
    w = re.findall(r"\w+", question); ident = sum(any(ch.isdigit() for ch in t) or (len(t) > 1 and t.isupper()) for t in w)
    return dict(neg_identifier_share=-ident/max(1, len(w)), overlap5=len(set(lexical_ids[:5]) & set(dense_ids[:5]))/5)

@dataclass(frozen=True)
class Router:
    """Escalate (use the strong context) when signal < threshold."""
    signal: str; threshold: float
    def route(self, signals): return dict(escalate=signals[self.signal] < self.threshold, signal=self.signal, value=signals[self.signal], threshold=self.threshold)

def cut(train, rate):
    s = sorted(train); k = round(rate*len(s)); return float("-inf") if k == 0 else float("inf") if k == len(s) else (s[k-1]+s[k])/2
def folds(ids, k=FOLDS, seed=SEED):
    o = sorted(ids); Random(seed).shuffle(o); return {q: i % k for i, q in enumerate(o)}
def fit(signal, cheap, strong, budget):
    """Best rate on the given (training) lists: highest mean score, then fewest escalations. Realised rate never exceeds the budget."""
    best = None
    for r in GRID:
        t = cut(signal, r); e = [s < t for s in signal]
        if mean(e) > budget+1e-12: continue
        key = (round(mean(b if x else a for a, b, x in zip(cheap, strong, e, strict=True)), 12), -mean(e))
        if best is None or key > best[0]: best = (key, t)
    return best[1]
def cross_fit(ids, signal, cheap, strong, budget, fold):
    route, cuts = {}, {}
    for f in sorted(set(fold.values())):
        tr = [i for i, q in enumerate(ids) if fold[q] != f]; t = cuts[f] = fit([signal[i] for i in tr], [cheap[i] for i in tr], [strong[i] for i in tr], budget)
        for i, q in enumerate(ids):
            if fold[q] == f: route[q] = signal[i] < t
    return [route[q] for q in ids], cuts
def random_routing(ids, route, cheap, strong, fold, draws=10_000, seed=SEED):
    """Same number of escalations in every fold, questions drawn at random."""
    rng = Random(seed); base = mean(cheap); d = [b-a for a, b in zip(cheap, strong, strict=True)]; g = {f: [i for i, q in enumerate(ids) if fold[q] == f] for f in set(fold.values())}
    n = {f: sum(route[i] for i in v) for f, v in g.items()}; got = mean(b if e else a for a, b, e in zip(cheap, strong, route, strict=True))
    x = sorted(base+sum(d[i] for f, v in sorted(g.items()) for i in rng.sample(v, n[f]))/len(ids) for _ in range(draws))
    return dict(mean=mean(x), p2_5=x[249], p97_5=x[9749], share_at_least_policy=sum(v >= got-1e-12 for v in x)/draws)

def test():
    rng = Random(7); n = 400; ids = [f"q{i:03}" for i in range(n)]; fo = folds(ids); s = [rng.random() for _ in ids]
    cheap = [1. if x > .4 else 0. for x in s]; strong = [.6 if x > .4 else .9 for x in s]
    r, cuts = cross_fit(ids, s, cheap, strong, .5, fo); v = mean(b if e else a for a, b, e in zip(cheap, strong, r)); assert v > max(mean(cheap), mean(strong))+.1 and all(.3 < c < .5 for c in cuts.values())
    q = random_routing(ids, r, cheap, strong, fo, 10_000); assert q["share_at_least_policy"] == 0 and q["mean"] < v
    assert not any(cross_fit(ids, s, cheap, cheap, .5, fo)[0]) and max(cuts.values()) < float("inf")
    r2, _ = cross_fit(ids, s, [0.]*n, [1.]*n, .5, fo); assert .4 < mean(r2) < .6  # strong always wins, the budget binds
    held = [1-x if fo[k] == 0 else x for k, x in zip(ids, strong)]; a, b = cross_fit(ids, s, cheap, strong, .5, fo)[1], cross_fit(ids, s, cheap, held, .5, fo)[1]; assert a[0] == b[0]  # held-out scores never reach that fold's threshold
    assert sorted(list(fo.values()).count(i) for i in range(5)) == [80]*5 and folds(ids[::-1]) == fo
    assert Router("m", .5).route(dict(m=.4))["escalate"] and not Router("m", .5).route(dict(m=.5))["escalate"]
    d = dense_signals([dict(cosine=.9-.1*i, document_id=str(i//2)) for i in range(6)]); assert abs(d["margin12"]-.1) < 1e-9 and d["docs5"] == 3
    l = lexical_signals("Mã SV 2024 là gì", list("abcde"), list("abxyz")); assert l["overlap5"] == .4 and l["neg_identifier_share"] == -.4; print("router tests ok")
if __name__ == "__main__": test()
