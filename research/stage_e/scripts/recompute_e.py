"""Independent recomputation of Stage E GAS, contrasts, C00 drift and Best Fixed. Shares no scoring, bootstrap or selection code with analyze_e/select_e.
recompute_e.py       both sealed judges against ANALYSIS.json
recompute_e.py test  random judgments pushed through analyze_e and through this file; reads no judgment, writes nothing"""
import hashlib, json, random, sys
from pathlib import Path
D = Path(__file__).resolve().parents[1]; E = D.parent/"stage_c/evaluation"; NEW = ("G021", "G023", "G024", "G001", "G002", "G003", "G005"); ARMS = ("C00", *NEW)
L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]
def grid(J, M, kind):
    G = {}
    for m in M:
        j, q = J[m["item_id"]], m["qid"]
        if kind[q] == "ABSTENTION_OR_INSUFFICIENT_EVIDENCE": g = float(j["abstention"] == "appropriate")
        else: c = j["required_claims"]; g = sum({"correct": 1, "partial": .5}.get(x["status"], 0)*bool(x["supported_by_context"]) for x in c)/len(c)
        G[m["config"], q] = g
    return G
def boot(d):
    rng = random.Random(1103); n = len(d); s = sorted(sum(rng.choices(d, k=n))/n for _ in range(10000)); return sum(d)/n, s[249], s[9749]
def choose(mean, cs, co, ci, gates, rep, tok):
    order = "G002 G021 G024 G023 G001 G005 G003".split(); good = [a for a in NEW if cs[a][1] > 0 and co[a][2] >= 0]
    if any(not gates[a] for a in good): return "UNRESOLVED_OWNER_REVIEW"
    if not good: return "C00"
    good.sort(key=lambda a: (-round(mean[a], 12), order.index(a))); top = good[0]; pool = [top]+[a for a in good[1:] if ci(top, a)[1] <= 0]
    return sorted(pool, key=lambda a: (-rep[a], round(tok[a], 6), order.index(a)))[0]
def compare(R, Js, hist=None):
    kind = {r["qid"]: r["gold_answer_kind"] for r in L(D/"evaluation/j000/G001.j000.jsonl")}; qs = sorted(kind); M = L(D/"evaluation/TREATMENT_MAPPING_SEALED.jsonl"); worst = 0; C = {}; mean = {}; Gs = {}
    assert len(qs) == 73 and len({(m["config"], m["qid"]) for m in M}) == len(ARMS)*73
    for k, J in Js.items():
        G = Gs[k] = grid(J, M, kind); mean[k] = {a: sum(G[a, q] for q in qs)/73 for a in ARMS}; f = lambda a, b: boot([G[a, q]-G[b, q] for q in qs])
        for a in NEW:
            C[k, a] = f(a, "C00"); c = R[k]["vs_c00"][a]; worst = max(worst, *(abs(x-y) for x, y in zip(C[k, a], (c["absolute"], *c["paired_bootstrap_95"]))), abs(mean[k][a]-R[k]["arms"][a]["metrics"]["gas"]))
        for ab, c in R[k]["between"].items(): worst = max(worst, *(abs(x-y) for x, y in zip(f(*ab.split("-")), (c["absolute"], *c["paired_bootstrap_95"]))))
        if hist: o = hist[k]; c = R[k]["c00_drift_stage_e_minus_stage_c"]; worst = max(worst, *(abs(x-y) for x, y in zip(boot([G["C00", q]-o[q] for q in qs]), (c["absolute"], *c["paired_bootstrap_95"]))))
    S = json.loads((D/"evaluation/GENERATION_SUMMARY.json").read_text("utf8")); tok = {a: sum(r["evidence_tokens"] for r in L(D/f"contexts/{a}.packing.jsonl"))/73 for a in NEW}
    sel = choose(mean["sonnet"], {a: C["sonnet", a] for a in NEW}, {a: C["sol", a] for a in NEW}, lambda a, b: boot([Gs["sonnet"][a, q]-Gs["sonnet"][b, q] for q in qs]), {a: all(R["gates"][a].values()) for a in NEW}, {a: S[a]["repeat_token_identical"] for a in NEW}, tok)
    return worst, sel, mean, C, kind
def main():
    Js, hist = {}, {}; km = {r["qid"]: r["gold_answer_kind"] for r in L(D/"evaluation/j000/G001.j000.jsonl")}; hm = [m for m in L(next((E.parent).rglob("full/evaluation/TREATMENT_MAPPING_SEALED.jsonl"))) if m["config"] == "G010B"]
    for k, f, o in (("sonnet", D/"evaluation/inbox/sonnet", E/"inbox/claude"), ("sol", D/"evaluation/inbox/sol/packets", E/"inbox/dev_sol/packets")):
        for d in (f, o):
            for l in (d/"SEALED_SHA256SUMS.txt").read_text().splitlines(): h, n = l.split("  ", 1); assert hashlib.sha256((d/n).read_bytes()).hexdigest() == h
        Js[k] = {y["item_id"]: y for p in f.glob("main_packet_*.judgments.jsonl") for y in L(p)}
        g = grid({y["item_id"]: y for p in o.glob("dev_packet_*.judgments.jsonl") for y in L(p)}, hm, km); hist[k] = {q: v for (_, q), v in g.items()}
    R = json.loads((D/"evaluation/ANALYSIS.json").read_text("utf8")); w, sel, mean, C, _ = compare(R, Js, hist)
    for k in Js:
        print(k, {a: round(v, 4) for a, v in mean[k].items()})
        for a in NEW: print("  ", a, "- C00", *(f"{x:+.4f}" for x in C[k, a]))
    ok = w < 1e-9 and sel == R["decision"]["selected"]; print("max diff", w, "selected", sel, "OK" if ok else "MISMATCH"); raise SystemExit(not ok)
def test():
    sys.path.insert(0, str(D/"scripts")); import analyze_e as Z
    rng = random.Random(7); items = {x["item_id"]: x for p in Z.Q.main+Z.Q.repeat for x in Z.A.rows(p)}; sd = {}; CS = Z.gas.CLAIM_STATUS
    strong = {m["item_id"] for m in L(D/"evaluation/TREATMENT_MAPPING_SEALED.jsonl") if m["config"] in ("G001", "G005", "G002")}  # force eligible arms so the tie-break path runs
    for k in ("sonnet", "sol"):
        def one(x):
            ab = x["answer"]["insufficient"]; s = x["item_id"] in strong and rng.random() < .9
            return dict(item_id=x["item_id"], abstention=(("appropriate" if x["gold_expected_behaviour"] == "ABSTAIN" else "inappropriate") if ab else "not_abstained"), required_claims=[dict(index=c["index"], status="correct" if s else rng.choice(CS), supported_by_context=s or rng.random() < .7) for c in x["gold_required_claims"]],
                        answer_claims=[], context_sufficiency="sufficient", conflict_handling="not_applicable", vietnamese_usability=2, rationale="synthetic")
        sd[k] = {(w, x["item_id"]): one(x) for w, ps in (("main", Z.Q.main), ("repeat", Z.Q.repeat)) for p in ps for x in Z.A.rows(p)}
    b = Z.F.schema.check; Z.F.schema.check = lambda j: []; R = Z.analyze(sd, {}, 0); Z.F.schema.check = b
    w, sel, *_ = compare(R, {k: {i: j for (t, i), j in v.items() if t == "main"} for k, v in sd.items()}); print("synthetic max diff", w, "eligible", R["decision"]["eligible"], "selected", R["decision"]["selected"], sel)
    assert w < 1e-9 and sel == R["decision"]["selected"]; print("test ok")
if __name__ == "__main__": test() if sys.argv[1:] == ["test"] else main()
