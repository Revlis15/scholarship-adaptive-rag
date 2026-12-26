"""SL26-RP1-STAGE-G-ANALYSIS-V3. analyze_g.decide (hypotheses, Holm, bootstrap, sign-flip, clusters, margin) is reused unchanged; Luna enters as the median of three.
analyze_g3.py test | analyze_g3.py dev_dependence. The held-out loader is added only after Final Test generation is frozen."""
import json, sys
from pathlib import Path
from random import Random
sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_g as G
import luna3
def run(sonnet, luna, docs, rerank):
    """sonnet = {arm: {qid: gas}}; luna = {"official"|"first"|"mean": {arm: {qid: gas or None}}}. Only 'official' decides. A question without an official Luna value is reported and leaves the Luna side only."""
    def side(l):
        miss = sorted({q for a in l.values() for q, v in a.items() if v is None}); full = {a: {q: v for q, v in x.items()} for a, x in l.items()}; return miss, full
    out = {}
    for k, l in luna.items():
        miss, full = side(l); keep = [q for q in docs if q not in miss]; r = G.decide(dict(sonnet=sonnet, luna=full), docs, rerank) if not miss else merge(sonnet, {a: {q: x[q] for q in keep} for a, x in full.items()}, docs, rerank); out[k] = r | dict(luna_missing=miss)
    o = out["official"]; v = lambda r: ({k: x["superiority"] for k, x in r["primary"].items()}, r["h3_secondary"] and r["h3_secondary"]["noninferior"])
    return dict(official=o, sensitivity={k: dict(contrasts=out[k]["contrasts"]["luna"], verdicts=v(out[k]), same_verdicts_as_official=v(out[k]) == v(o)) for k in out if k != "official"})
def merge(sonnet, luna, docs, rerank):
    keep = next(iter(luna.values())); a = G.decide(dict(sonnet=sonnet, luna=sonnet), docs, rerank); b = G.decide(dict(sonnet=luna, luna=luna), {q: docs[q] for q in keep}, rerank)["contrasts"]["luna"]
    for k, x in a["primary"].items(): x["superiority"] = x["holm_p"] <= .05 and a["contrasts"]["sonnet"][k]["paired_bootstrap_95"][0] > 0 and b[k]["paired_bootstrap_95"][1] >= 0; x["robust_to_shared_sources"] = x["superiority"] and a["contrasts"]["sonnet"][k]["cluster_bootstrap_95"][0] > 0; x["opposite_sign_in_luna"] = a["contrasts"]["sonnet"][k]["absolute"]*b[k]["absolute"] < 0
    h = a["h3_secondary"]
    if h: h["luna_difference"] = b["ADAPTIVE-G024R"]["absolute"]; h["noninferior"] = h["sonnet_lower"] > -G.MARGIN and h["luna_difference"] > -G.MARGIN and rerank < 1
    a["contrasts"]["luna"] = b; return a
def dev_dependence():
    ids = json.loads((G.R/"stage_f/evaluation/F0_RESULT.json").read_text("utf8"))["folds"]; S = json.loads((G.R/"stage_e/evaluation/GAS_BY_QUESTION.json").read_text("utf8")); q = next(p/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended/QREL_DOCUMENT_LEVEL.jsonl" for p in G.R.parents if (p/"dataset_final_acceptance").exists()); docs = {i: set() for i in ids}
    for l in q.read_text("utf8").split("\n"):
        if l.strip() and (r := json.loads(l))["qid"] in docs and r["relevance"] > 0: docs[r["qid"]].add(r["docid"])
    c = G.clusters(docs); print(len(ids), "questions", len(c), "clusters, largest", max(map(len, c)))
    for j in ("sonnet", "sol"): r = G.one(S[f"{j}:G024:stage_e"], S[f"{j}:C00:stage_e"], c); print(j, "p", round(r["sign_flip_p"], 3), "question CI", r["paired_bootstrap_95"], "cluster CI", r["cluster_bootstrap_95"])  # Stage E was judged by Sonnet and Sol
def test():
    q = [f"q{i:02}" for i in range(66)]; docs = {x: {f"d{i}"} for i, x in enumerate(q)}; z = dict.fromkeys(q, 0.); up = {x: float(i < 14) for i, x in enumerate(q)}; s = dict(C00=z, G024=up, G024R=up, ADAPTIVE=up)
    r = run(s, dict(official=s, first=dict(s, G024=z, C00=up), mean=s), docs, .3); assert r["official"]["primary"]["G024-C00"]["superiority"] and r["official"]["h3_secondary"]["noninferior"]
    assert not r["sensitivity"]["first"]["same_verdicts_as_official"] and r["sensitivity"]["mean"]["same_verdicts_as_official"] and r["official"]["primary"]["G024-C00"]["superiority"]  # a sensitivity result never changes the official one
    n = run(s, dict(official=dict(s, G024=dict(up, q00=None))), docs, .3)["official"]; assert n["luna_missing"] == ["q00"] and n["primary"]["G024-C00"]["superiority"] and n["contrasts"]["luna"]["G024-C00"]["n_pairs"] == 65 and n["contrasts"]["sonnet"]["G024-C00"]["n_pairs"] == 66
    a, b = G.decide(dict(sonnet=s, luna=s), docs, .3), merge(s, s, docs, .3); assert a == b; rng = Random(3); w = {k: {x: rng.choice((0., .5, 1.)) for x in q} for k in s}; u = {k: {x: rng.choice((0., .5, 1.)) for x in q} for k in s}; assert G.decide(dict(sonnet=w, luna=u), docs, .3) == merge(w, u, docs, .3); print("analyze_g3 tests ok")
if __name__ == "__main__": dict(test=test, dev_dependence=dev_dependence)[sys.argv[1]]()
