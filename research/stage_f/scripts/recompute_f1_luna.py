"""Independent recomputation of F1. Imports none of router, analyze_fg, stagec_gas or the audit module. Written before any score was read."""
import json, random
from pathlib import Path
F = Path(__file__).resolve().parents[1]; R = F.parent; E = F/"evaluation"; L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]
M = L(E/"TREATMENT_MAPPING_SEALED.jsonl"); items = {x["item_id"]: x for p in (E/"packets").glob("main_*.jsonl") for x in L(p)}; g = {}
for j, f in (("sonnet", "sonnet"), ("luna", "luna/packets")):
    y = {x["item_id"]: x for p in (E/"inbox"/f).glob("main_*.judgments.jsonl") for x in L(p)}
    for m in M:
        x, z = items[m["item_id"]], y[m["item_id"]]
        if x["gold_expected_behaviour"] == "ABSTAIN": v = 1.0 if z["abstention"] == "appropriate" else 0.0
        else: v = sum({"correct": 1, "partial": .5}.get(c["status"], 0) for c in z["required_claims"] if c["supported_by_context"])/len(x["gold_required_claims"])
        g.setdefault((j, m["config"]), {})[m["qid"]] = v
ids = sorted(g["sonnet", "G024"]); assert len(ids) == 73; order = ids[:]; random.Random(1103).shuffle(order); fold = {q: i % 5 for i, q in enumerate(order)}
m12 = {r["qid"]: r["chunk_top50"][0]["cosine"]-r["chunk_top50"][1]["cosine"] for r in L(R/"evidence/main/rankings.jsonl")}; a, b = g["sonnet", "G024"], g["sonnet", "G024R"]
def learn(train):
    s = sorted(m12[q] for q in train); best = None
    for i in range(11):
        k = round(i/10*len(s)); t = float("-inf") if k == 0 else float("inf") if k == len(s) else (s[k-1]+s[k])/2; e = [q for q in train if m12[q] < t]
        if len(e)/len(train) > .5+1e-12: continue
        key = (round(sum(b[q] if q in set(e) else a[q] for q in train)/len(train), 12), -len(e))
        if best is None or key > best[0]: best = (key, t)
    return best[1]
cut = {f: learn([q for q in ids if fold[q] != f]) for f in range(5)}; route = {q: m12[q] < cut[fold[q]] for q in ids}; final = learn(ids); res = json.loads((E/"F1_RESULT.json").read_text("utf8")); worst = 0.
def ci(d):
    r = random.Random(1103); n = len(d); m = sorted(sum(d[r.randrange(n)] for _ in range(n))/n for _ in range(10000)); return sum(d)/n, m[249], m[9749]
assert res["routes"] == route and res["final_threshold"] == final and all(res["fold_thresholds"][str(f)] == cut[f] for f in cut)
for j in ("sonnet", "luna"):
    w, s = g[j, "G024"], g[j, "G024R"]; p = {q: s[q] if route[q] else w[q] for q in ids}
    for name, x, y in (("vs_g024", p, w), ("vs_g024r", p, s), ("g024r_vs_g024", s, w)):
        mine = ci([x[q]-y[q] for q in ids]); v = res[j][name]; their = (v["absolute"], *v["paired_bootstrap_95"]); worst = max(worst, *(abs(u-t) for u, t in zip(mine, their))); print(j, name, [round(u, 4) for u in mine], [round(t, 4) for t in their])
print("routes, fold cuts and final cut identical; largest difference", worst); assert worst < .006
