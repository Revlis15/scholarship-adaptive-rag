"""Independent recheck of the A002 primary analysis. Does not import router.py, a002_replay.py or the GAS module."""
import json, random, re
from pathlib import Path
F = Path(__file__).resolve().parents[1]; E = F.parent/"stage_e"; J = lambda p: json.loads(p.read_text("utf8")); O = J(F/"a002/A002_RESULT.json"); P = O["primary"]; G = J(E/"evaluation/GAS_BY_QUESTION.json"); fold = J(F/"evaluation/F0_RESULT.json")["folds"]; ids = sorted(fold)
text = {r["qid"]: r["question"] for r in map(json.loads, (l for l in (E/"contexts/G003.bundle.jsonl").read_text("utf8").split("\n") if l))}
def share(t):
    w = re.findall(r"\w+", t); return -sum(1 for x in w if any(c.isdigit() for c in x) or (len(x) > 1 and x.isupper()))/len(w)
sig = {q: share(text[q]) for q in ids}; route = {q: sig[q] < P["thresholds"][str(fold[q])] for q in ids}; assert route == {q: bool(v) for q, v in O["routes_primary"].items()}, [q for q in ids if route[q] != bool(O["routes_primary"][q])]
for j, k in (("sonnet", "fit"), ("sol", "sol")):
    a, b = G[f"{j}:C00:stage_e"], G[f"{j}:G003:stage_e"]; d = [b[q]-a[q] if route[q] else 0. for q in ids]; r = random.Random(1103); m = sorted(sum(d[r.randrange(73)] for _ in ids)/73 for _ in range(10000)); v = P[k]["vs_base"]
    assert abs(sum(d)/73-v["absolute"]) < 1e-12 and max(abs(m[249]-v["paired_bootstrap_95"][0]), abs(m[9749]-v["paired_bootstrap_95"][1])) < .006; print(j, round(sum(d)/73, 4), [round(m[249], 4), round(m[9749], 4)], "routed", sum(route.values()))
def train_gain(q0, t): return sum(G["sonnet:G003:stage_e"][q]-G["sonnet:C00:stage_e"][q] for q in ids if fold[q] != q0 and sig[q] < t)
for f in sorted(set(fold.values())):  # no other cut on the train folds gives a larger gain than the learned one
    t = P["thresholds"][str(f)]; best = max([0.]+[train_gain(f, x+1e-9) for x in set(sig[q] for q in ids if fold[q] != f)]); print("fold", f, "threshold", t, "train gain", round(train_gain(f, t), 4), "best possible cut", round(best, 4))
print("recheck ok")
# Sensitivity, after the result: the protocol sentence can also be read as "two characters or more" for digits too. Grid learning re-implemented here.
def alt(t): w = re.findall(r"\w+", t); return -sum(1 for x in w if len(x) > 1 and (any(c.isdigit() for c in x) or x.isupper()))/len(w)
s2 = {q: alt(text[q]) for q in ids}; a, b = G["sonnet:C00:stage_e"], G["sonnet:G003:stage_e"]; go = {}
for f in sorted(set(fold.values())):
    tr = [q for q in ids if fold[q] != f]; o = sorted(s2[q] for q in tr); best = (0., 0, float("-inf"))
    for i in range(11):
        k = round(i/10*len(o)); t = float("-inf") if k == 0 else float("inf") if k == len(o) else (o[k-1]+o[k])/2; e = [q for q in tr if s2[q] < t]; key = (round(sum(b[q]-a[q] for q in e), 9), -len(e), t); best = max(best, key)
    go |= {q: s2[q] < best[2] for q in ids if fold[q] == f}
for j in ("sonnet", "sol"): print("sensitivity", j, "routed", sum(go.values()), "delta", round(sum(G[f"{j}:G003:stage_e"][q]-G[f"{j}:C00:stage_e"][q] for q in ids if go[q])/73, 4))
