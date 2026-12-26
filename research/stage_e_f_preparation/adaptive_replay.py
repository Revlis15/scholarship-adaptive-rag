"""PREPARATION ONLY (Stage F not approved). Offline replay of selective reranking: per question use the cheap context unless a label-free
dense signal is low, then use the reranked context. No generation, no judge. The threshold is learned inside cross-validation folds so
no question is scored with a threshold chosen on itself. main() runs synthetic tests only; it never opens project scores."""
from random import Random
from statistics import mean

def signals(dense_top50):
    """Label-free, computable at run time from the dense list alone."""
    c = [x["cosine"] for x in dense_top50]
    return dict(margin12=c[0]-c[1], margin15=c[0]-c[4], top1=c[0], docs5=len({x["document_id"] for x in dense_top50[:5]}))

def policy(signal, t): return [s < t for s in signal]                       # True = escalate to rerank
def value(cheap, strong, esc): return [b if e else a for a, b, e in zip(cheap, strong, esc, strict=True)]
GRID = [i/10 for i in range(11)]                                             # target escalation rates, fixed in advance
def cut(train, rate):
    s = sorted(train); k = round(rate*len(s)); return float("-inf") if k == 0 else float("inf") if k == len(s) else (s[k-1]+s[k])/2

def cross_fit(signal, cheap, strong, penalty=0.0, folds=5, seed=1103):
    """Out-of-fold routes. Objective on the training folds: mean GAS - penalty*escalation rate; ties go to fewer escalations."""
    n = len(signal); idx = list(range(n)); Random(seed).shuffle(idx); route, cuts = [None]*n, []
    for f in range(folds):
        test = set(idx[f::folds]); tr = [i for i in range(n) if i not in test]
        def obj(r):
            t = cut([signal[i] for i in tr], r); e = policy([signal[i] for i in tr], t)
            return mean(value([cheap[i] for i in tr], [strong[i] for i in tr], e))-penalty*mean(e)
        r = max(GRID, key=lambda r: (round(obj(r), 12), -r)); t = cut([signal[i] for i in tr], r); cuts.append(t)
        for i in test: route[i] = signal[i] < t
    return route, cuts

def test():
    rng = Random(7); n = 400; s = [rng.random() for _ in range(n)]
    cheap = [1.0 if x > .5 else 0.0 for x in s]; strong = [.6 if x > .5 else .9 for x in s]   # informative signal
    r, cuts = cross_fit(s, cheap, strong); v = mean(value(cheap, strong, r))
    assert v > max(mean(cheap), mean(strong))+.1 and all(.4 < c < .6 for c in cuts)
    noise = [rng.random() for _ in range(n)]; r2, _ = cross_fit(noise, cheap, strong)            # useless signal gives no real gain
    assert mean(value(cheap, strong, r2)) < v-.1
    assert not any(cross_fit(s, cheap, cheap)[0])                                                  # no benefit -> never escalate
    assert all(policy(s, float("inf"))) and not any(policy(s, float("-inf")))
    d = [dict(cosine=.9-.1*i, document_id=str(i//2)) for i in range(6)]; assert abs(signals(d)["margin12"]-.1) < 1e-9 and signals(d)["docs5"] == 3
    print("synthetic tests ok")
if __name__ == "__main__": test()
