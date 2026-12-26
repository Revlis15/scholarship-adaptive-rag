"""Independent recomputation of the final held-out analysis. Imports none of the project's analysis, GAS, audit or aggregation modules. Written before any joint score existed.
Uses numpy for the resampling with its own generator, so intervals agree only up to Monte Carlo error; point values, medians, exact p values, Holm and verdicts must agree."""
import hashlib, itertools, json, sys
from pathlib import Path
import numpy as np
G = Path(__file__).resolve().parents[1]; E = G/"joint/evaluation"; L = lambda p: [json.loads(x) for x in Path(p).read_text("utf8").split("\n") if x.strip()]
def gas(x, y):
    if x["gold_expected_behaviour"] == "ABSTAIN": return 1. if y["abstention"] == "appropriate" else 0.
    return sum({"correct": 1., "partial": .5}.get(c["status"], 0.) for c in y["required_claims"] if c["supported_by_context"])/len(x["gold_required_claims"])
def flip(d):
    """Exact p by dynamic programming over integer-scaled sums (all GAS values are fractions with a small common denominator)."""
    k = 27720; v = [round(abs(a)*k) for a in d if abs(a) > 1e-12]; assert all(abs(abs(a)*k-round(abs(a)*k)) < 1e-6 for a in d)
    if not v: return 1., 0
    t = abs(sum(round(a*k) for a in d)); dist = {0: 1}
    for x in v:
        n = {}
        for s, c in dist.items(): n[s+x] = n.get(s+x, 0)+c; n[s-x] = n.get(s-x, 0)+c
        dist = n
    return sum(c for s, c in dist.items() if abs(s) >= t)/2**len(v), len(v)
def boot(d, seed=7): r = np.random.default_rng(seed); d = np.array(d); return np.sort(d[r.integers(0, len(d), (20000, len(d)))].mean(1))
def main():
    items = {x["item_id"]: x for p in (E/"packets").glob("main_*.jsonl") for x in L(p)}; M = {(m["config"], m["qid"]): m["item_id"] for m in L(E/"TREATMENT_MAPPING_SEALED.jsonl")}; res = json.loads((E/"FINAL_RESULT.json").read_text("utf8")); worst = 0.; ci_worst = 0.
    pol = json.loads((G.parent/"stage_f/FINAL_ADAPTIVE_POLICY.json").read_text("utf8"))["threshold"]; route = {}
    for x, d in (("exec", "G-V-ONLINE"), ("exec_t", "G-T-ONLINE")):
        for p in (G/x/"raw"/d/"items/adaptive").glob("*.json"): r = json.loads(p.read_text("utf8")); c = [z["cosine"] for z in r["dense_top50"]]; route[r["qid"]] = c[0]-c[1] < pol
    qs = sorted(route); assert len(qs) == 66; J = {}
    rd = lambda f: {y["item_id"]: y for p in (E/"inbox"/f).glob("main_*.judgments.jsonl") for y in L(p)}
    J["sonnet"] = {i: gas(items[i], y) for i, y in rd("sonnet").items()}; P = [{i: gas(items[i], y) for i, y in rd(f"luna_pass{k}/packets").items()} for k in (1, 2, 3)]; J["luna"] = {i: sorted(p[i] for p in P)[1] for i in items}
    def arm(j, a, q): return J[j][M["G024R" if route[q] else "G024", q] if a == "ADAPTIVE" else M[a, q]]
    split = {json.loads(x)["qid"]: s for s, d in (("VALIDATION", "validation"), ("TEST", "test")) for x in (G/d/"C00.bundle.jsonl").read_text("utf8").split("\n") if x}; p1 = {}
    for j in ("sonnet", "luna"):
        for name, t in res["pooled"]["official"]["contrasts"][j].items():
            a, b = name.split("-"); d = [arm(j, a, q)-arm(j, b, q) for q in qs]; p, n = flip(d); m = boot(d); worst = max(worst, abs(np.mean(d)-t["absolute"])); ci = (m[499], m[19499]); ci_worst = max(ci_worst, *(abs(u-v) for u, v in zip(ci, t["paired_bootstrap_95"])), abs(m[999]-t["lower_one_sided_95"])); assert n == t["nonzero"] and abs(p-t["sign_flip_p"]) < (1e-9 if n <= 20 else .02), (name, p, t["sign_flip_p"])
            p1[j, name] = p, ci, float(np.mean(d)), float(m[999]); print(j, name, "diff", round(float(np.mean(d)), 4), "CI", [round(float(u), 4) for u in ci], "exact p", round(p, 4), "reported p", round(t["sign_flip_p"], 4))
        for s, r in res["by_split"].items():
            q2 = [q for q in qs if s in ("POOLED", split[q])]
            for a, v in r["gas"][j].items(): worst = max(worst, abs(np.mean([arm(j, a, q) for q in q2])-v))
    h = {k: p1["sonnet", k][0] for k in ("ADAPTIVE-G024", "G024-C00")}; lo, hi = sorted(h, key=h.get); hol = {lo: min(1, 2*h[lo])}; hol[hi] = max(hol[lo], h[hi])
    for k, v in hol.items(): sup = v <= .05 and p1["sonnet", k][1][0] > 0 and p1["luna", k][1][1] >= 0; assert sup == res["pooled"]["official"]["primary"][k]["superiority"], k; print("Holm", k, round(v, 4), "superiority", sup)
    ni = p1["sonnet", "ADAPTIVE-G024R"][3] > -.05 and p1["luna", "ADAPTIVE-G024R"][2] > -.05 and np.mean(list(route.values())) < 1; assert ni == res["pooled"]["official"]["h3_secondary"]["noninferior"]; print("H3 noninferior", bool(ni), "reranked", sum(route.values()), "of 66")
    print("largest point difference", worst, "largest interval difference", round(float(ci_worst), 4)); assert worst < 1e-9 and ci_worst < .012
def test():
    for d in ([.5]*6, [1., -.5, .25, 1/3], [0.]*4, [.5, .5, -.5, 1., 1/3, 1/7]):
        x = [v for v in d if v]; t = abs(sum(x))-1e-9; e = sum(abs(sum(s*v for s, v in zip(z, x))) >= t for z in itertools.product((1, -1), repeat=len(x)))/2**len(x) if x else 1.; assert abs(flip(d)[0]-e) < 1e-12, d
    print("recompute tests ok")
if __name__ == "__main__": test() if sys.argv[1:] == ["test"] else main()
