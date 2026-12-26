"""A002 offline replay under a002/A002_PROTOCOL_FREEZE.md.  a002_replay.py test | run"""
import hashlib, json, sys
from pathlib import Path
from statistics import mean
F = Path(__file__).resolve().parents[1]; R = F.parent; sys.path[:0] = [str(F/"scripts"), str(R/"stage_c/execution/scripts")]
import router as W
import stagec_gas as gas
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest(); L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]
STAGE_E = "452234bba33e8504f7137093397a7bfca51d810ef5c28971f7ff75ba5d181927"; QREL = "29a674a33661f7f8663fa0ee6ec4854fc40dd9873fb6d2a493997ed1f81a129b"
one = lambda p, q: {k: v for k, v in gas.paired(p, q).items() if k != "classification"}

def replay(ids, sig, base, alt, fold, others=None):
    route, cuts = W.cross_fit(ids, sig, base, alt, 1., fold)
    def report(a, b):
        p = [y if e else x for x, y, e in zip(a, b, route, strict=True)]; d = [y-x for x, y, e in zip(a, b, route) if e]
        return dict(policy=mean(p), always_base=mean(a), always_alt=mean(b), vs_base=one(p, a), vs_alt=one(p, b), random_same_rate=W.random_routing(ids, route, a, b, fold),
                    routed_gain=sum(x > 0 for x in d), routed_loss=sum(x < 0 for x in d), routed_same=sum(x == 0 for x in d), oracle_ceiling_label_using=mean(map(max, a, b)))
    return dict(thresholds=cuts, routed=sum(route), rate=sum(route)/len(ids), fit=report(base, alt), **{k: report(*v) for k, v in (others or {}).items()}), route

def compatible():
    E = R/"stage_e"; z = E/"STAGE_E_RESEARCH_FREEZE.sha256"; assert sha(z) == STAGE_E; pin = {n: h for h, n in (l.split("  ", 1) for l in z.read_text("utf8").splitlines())}
    use = ["evaluation/GAS_BY_QUESTION.json", "evaluation/ANALYSIS.json", "contexts/CONTEXT_REPORT.json", *(f"contexts/{a}.{k}.jsonl" for a in ("G002", "G003") for k in ("bundle", "packing"))]
    for n in use: assert sha(E/n) == pin[n], n
    rep = json.loads((E/"contexts/CONTEXT_REPORT.json").read_text("utf8")); c0 = {r["qid"]: r for r in L(R/"stage_c/bundle/c00_e004m_dense_top5.bundle.jsonl")}; B = {a: {r["qid"]: r for r in L(E/f"contexts/{a}.bundle.jsonl")} for a in ("G002", "G003")}
    assert rep["G002"]["prompt_sha256"] == rep["G003"]["prompt_sha256"] == next(iter(c0.values()))["prompt_sha256"] and rep["G002"]["system_sha256"] == rep["G003"]["system_sha256"] == rep["G001"]["system_sha256"]
    for a in B: assert set(B[a]) == set(c0) and all(B[a][q]["question"] == c0[q]["question"] and B[a][q]["k"] == 5 for q in c0)
    cf = {a: json.loads((E/f"execution/configs/E-{a}.json").read_text("utf8")) for a in ("G002", "G003")}; strip = lambda c: {k: v for k, v in c.items() if k not in ("config_id", "experiment", "inputs", "output_prefix", "name", "description")}
    diff = [k for k in strip(cf["G002"]) if strip(cf["G002"])[k] != strip(cf["G003"]).get(k)]; assert not diff, diff
    return json.loads((E/"evaluation/GAS_BY_QUESTION.json").read_bytes()), {"C00": c0} | B

def main():
    for l in (F/"a002/SHA256SUMS_A002_FREEZE.txt").read_text("utf8").splitlines(): h, n = l.split("  ", 1); assert sha(F/n) == h, n
    G, B = compatible(); ids = sorted(B["C00"]); assert len(ids) == 73; fold = W.folds(ids); g = lambda k, a: [G[f"{k}:{a}:stage_e"][q] for q in ids]
    ch = lambda a, q: [p["chunk_id"] for p in B[a][q]["passages"]]; s = {q: W.lexical_signals(B["C00"][q]["question"], ch("G002", q), ch("C00", q)) for q in ids}
    gold = next(p/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended/QREL_DOCUMENT_LEVEL.jsonl" for p in F.parents if (p/"dataset_final_acceptance").exists()); assert sha(gold) == QREL
    rel = {}
    for r in L(gold):
        if r["qid"] in B["C00"] and r["relevance"] > 0: rel.setdefault(r["qid"], set()).add(r["docid"])
    rq = [q for q in ids if rel.get(q)]; rec = lambda a, q: len({p["document_id"] for p in B[a][q]["passages"]} & rel[q])/len(rel[q])
    out = dict(status="PROVISIONAL_NOT_HUMAN_VALIDATED, exploratory, offline replay", protocol=sha(F/"a002/A002_PROTOCOL_FREEZE.md"), recall_questions=len(rq))
    for name, sig, alt in (("primary", "neg_identifier_share", "G003"), ("secondary_bm25", "neg_identifier_share", "G002"), ("descriptive_overlap_hybrid", "overlap5", "G003"), ("descriptive_overlap_bm25", "overlap5", "G002")):
        r, route = replay(ids, [s[q][sig] for q in ids], g("sonnet", "C00"), g("sonnet", alt), fold, {"sol": (g("sol", "C00"), g("sol", alt))}); e = dict(zip(ids, route))
        r["doc_recall_shown"] = dict(base=mean(rec("C00", q) for q in rq), alt=mean(rec(alt, q) for q in rq), policy=mean(rec(alt if e[q] else "C00", q) for q in rq)); r["alt"] = alt; r["signal"] = sig; out[name] = r
        if name == "primary": out["routes_primary"] = e
    p = out["primary"]; out["enters_adaptive_candidate"] = p["fit"]["vs_base"]["paired_bootstrap_95"][0] > 0 and not p["sol"]["vs_base"]["paired_bootstrap_95"][1] < 0
    (F/"a002/A002_RESULT.json").open("x").write(json.dumps(out, indent=1)); print(json.dumps(out, indent=None)[:9000])

def test():
    from random import Random
    W.test(); r = Random(5); ids = [f"q{i:02}" for i in range(73)]; s = [-r.random() for _ in ids]; a = [0. if x < -.7 else 1. for x in s]; b = [1. if x < -.7 else .2 for x in s]; fo = W.folds(ids)
    o, e = replay(ids, s, a, b, fo, {"sol": (a, a)}); assert o["fit"]["policy"] > max(o["fit"]["always_base"], o["fit"]["always_alt"]) and o["fit"]["routed_loss"] <= 3 and o["sol"]["vs_base"]["absolute"] == 0 and o["fit"]["oracle_ceiling_label_using"] >= o["fit"]["policy"]
    o, e = replay(ids, s, a, [x-.5 for x in a], fo); assert o["routed"] == 0 and o["fit"]["vs_base"]["absolute"] == 0  # a dominated branch is never used
    compatible(); print("a002 tests ok, data compatible")
if __name__ == "__main__": test() if sys.argv[1:] == ["test"] else main()
