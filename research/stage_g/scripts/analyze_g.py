"""SL26-RP1-STAGE-G-ANALYSIS-V2. Pooled, single-look analysis of Validation + Test under VALIDATION_PROTOCOL_V2.md.  analyze_g.py test | analyze_g.py dev_dependence
No held-out file is read by this version; the loader is added only after the owner opens the splits."""
import json, sys
from pathlib import Path
from random import Random
from statistics import mean
R = Path(__file__).resolve().parents[2]; sys.path[:0] = [str(R/"stage_f/scripts")]
import analyze_fg as Z
B, SEED, MARGIN = 10000, 1103, .05
def clusters(docs):
    """docs = {qid: set of relevant source documents}. Questions that share a document, directly or through a chain, form one cluster; no document = own cluster."""
    root = {q: q for q in docs}; first = {}
    def f(q):
        while root[q] != q: q = root[q]
        return q
    for q in sorted(docs):
        for d in docs[q]:
            if d in first: root[f(q)] = f(first[d])
            else: first[d] = q
    out = {}
    for q in sorted(docs): out.setdefault(f(q), []).append(q)
    return list(out.values())
def cluster_boot(d, groups):
    r = Random(SEED); g = [(sum(d[q] for q in c), len(c)) for c in groups]; n = len(g); m = []
    for _ in range(B): x = [g[r.randrange(n)] for _ in range(n)]; m.append(sum(a for a, _ in x)/sum(b for _, b in x))
    return sorted(m)
def one(a, b, groups):
    q = sorted(a); d = {i: a[i]-b[i] for i in q}; s = Z.contrast([a[i] for i in q], [b[i] for i in q]); m = cluster_boot(d, groups)
    return s | dict(clusters=len(groups), cluster_bootstrap_95=[m[249], m[9749]], cluster_lower_one_sided_95=m[499], cluster_sign_flip_p=Z.sign_flip([sum(d[i] for i in c) for c in groups]))
def decide(g, docs, rerank):
    """g = {judge: {arm: {qid: gas}}} on all held-out questions, judged in one batch. ADAPTIVE may be absent; then H2 alone is primary and needs no correction."""
    c = clusters(docs); arms = set(g["sonnet"]); prim = [p for p in (("ADAPTIVE", "G024"), ("G024", "C00")) if set(p) <= arms]; more = [p for p in (("ADAPTIVE", "G024R"), ("ADAPTIVE", "C00"), ("G024R", "G024")) if set(p) <= arms]
    t = {j: {f"{a}-{b}": one(x[a], x[b], c) for a, b in prim+more} for j, x in g.items()}; adj = Z.holm({f"{a}-{b}": t["sonnet"][f"{a}-{b}"]["sign_flip_p"] for a, b in prim}); out = {}
    for k, p in adj.items():
        s, o = t["sonnet"][k], t["luna"][k]; sup = p <= .05 and s["paired_bootstrap_95"][0] > 0 and o["paired_bootstrap_95"][1] >= 0
        out[k] = dict(holm_p=p, superiority=sup, robust_to_shared_sources=sup and s["cluster_bootstrap_95"][0] > 0, opposite_sign_in_luna=s["absolute"]*o["absolute"] < 0)
    h3 = None
    if ("ADAPTIVE", "G024R") in more: s, o = (t[j]["ADAPTIVE-G024R"] for j in ("sonnet", "luna")); h3 = dict(margin=MARGIN, sonnet_lower=s["lower_one_sided_95"], luna_difference=o["absolute"], rerank_share=rerank, noninferior=s["lower_one_sided_95"] > -MARGIN and o["absolute"] > -MARGIN and rerank < 1, robust_to_shared_sources=s["cluster_lower_one_sided_95"] > -MARGIN)
    return dict(contrasts=t, primary=out, h3_secondary=h3)
def dev_dependence():
    ids = json.loads((R/"stage_f/evaluation/F0_RESULT.json").read_text("utf8"))["folds"]; G = json.loads((R/"stage_e/evaluation/GAS_BY_QUESTION.json").read_text("utf8"))
    q = next(p/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended/QREL_DOCUMENT_LEVEL.jsonl" for p in R.parents if (p/"dataset_final_acceptance").exists()); docs = {i: set() for i in ids}
    for l in q.read_text("utf8").split("\n"):
        if l.strip():
            r = json.loads(l)
            if r["qid"] in docs and r["relevance"] > 0: docs[r["qid"]].add(r["docid"])
    c = clusters(docs); print("dev questions", len(ids), "clusters", len(c), "largest", sorted(map(len, c), reverse=True)[:6], "singletons", sum(len(x) == 1 for x in c)); out = {}
    for j in ("sonnet", "luna"):
        r = one(G[f"{j}:G024:stage_e"], G[f"{j}:C00:stage_e"], c); w = lambda x: x[1]-x[0]; out[j] = dict(question=r["paired_bootstrap_95"], cluster=r["cluster_bootstrap_95"], width_ratio=w(r["cluster_bootstrap_95"])/w(r["paired_bootstrap_95"]), p_question=r["sign_flip_p"], p_cluster=r["cluster_sign_flip_p"]); print(j, json.dumps(out[j]))
def test():
    q = [f"q{i:02}" for i in range(66)]; docs = {x: {f"d{i}"} for i, x in enumerate(q)}; z = dict.fromkeys(q, 0.); up = {x: float(i < 14) for i, x in enumerate(q)}
    assert clusters({"a": {1}, "b": {1, 2}, "c": {2}, "d": set(), "e": set()}) == [["a", "b", "c"], ["d"], ["e"]] or sorted(map(len, clusters({"a": {1}, "b": {1, 2}, "c": {2}, "d": set(), "e": set()}))) == [1, 1, 3]
    r = decide({j: dict(C00=z, G024=up, ADAPTIVE=up, G024R=up) for j in ("sonnet", "luna")}, docs, .4); p = r["primary"]; assert p["G024-C00"]["superiority"] and p["G024-C00"]["robust_to_shared_sources"] and not p["ADAPTIVE-G024"]["superiority"] and r["h3_secondary"]["noninferior"]
    r = decide({j: dict(C00=z, G024=up) for j in ("sonnet", "luna")}, {x: {"same"} if i < 14 else {x} for i, x in enumerate(q)}, 0); p = r["primary"]["G024-C00"]; assert p["superiority"] and not p["robust_to_shared_sources"] and list(r["primary"]) == ["G024-C00"] and r["h3_secondary"] is None  # all gain from one source
    r = decide(dict(sonnet=dict(C00=z, G024=up), luna=dict(C00=up, G024=z)), docs, 0); assert not r["primary"]["G024-C00"]["superiority"]
    r = decide({j: dict(C00=z, G024=z, ADAPTIVE=z, G024R=up) for j in ("sonnet", "luna")}, docs, .4); assert not r["h3_secondary"]["noninferior"]; r = decide({j: dict(C00=z, G024=z, ADAPTIVE=z, G024R=z) for j in ("sonnet", "luna")}, docs, 1.); assert not r["h3_secondary"]["noninferior"]; print("stage g analysis tests ok")
if __name__ == "__main__": dict(test=test, dev_dependence=dev_dependence)[sys.argv[1]]()
