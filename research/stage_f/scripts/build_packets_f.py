"""Blinded packets for one judging batch, same item format and redaction as Stage E. Prints counts only.
build_packets_f.py sample   20 repeats, drawn before any G024R output | build_packets_f.py f1"""
import hashlib, json, random, sys
from pathlib import Path
F = Path(__file__).resolve().parents[1]; R = F.parent; C = R/"stage_c"; sys.path[:0] = [str(C/"execution/scripts")]
import stagec_judge_packets as P
GOLD = next(p/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended/GOLDEN_CORE.jsonl" for p in F.parents if (p/"dataset_final_acceptance").exists()); C0 = C/"bundle/c00_e004m_dense_top5.bundle.jsonl"; SEED = 20261225
def item(b, r, g):
    o = r["parsed"]; ans, n = P.scrub(o["answer"]); k = P.BEHAVIOUR[g["answer_kind"]]
    return dict(question=b["question"], passages=[dict(label=p["label"], text=p["text"]) for p in b["passages"]], gold_expected_behaviour=k, gold_required_claims=[] if k == "ABSTAIN" else [dict(index=i, claim=c["factual_component"]) for i, c in enumerate(g["components"], 1)],
        answer=dict(answer=ans, citations=o["citations"], insufficient=o["insufficient"])), n
def build(arms, pairs, gold, out, used, seed=SEED):
    """arms = {name: (bundle rows, j000 rows)}. An answer identical in question, passages and answer to one of an earlier arm is judged once and mapped to both."""
    assert not (out/"packets").exists(); rng = random.Random(seed); items, seen, shared, failed, scrubs = [], {}, [], [], 0
    for a, (b, j) in arms.items():
        b = {r["qid"]: r for r in b}
        for r in sorted(j, key=lambda r: r["qid"]):
            q = r["qid"]
            if r["generation_failure"]: failed.append([a, q]); continue
            it, n = item(b[q], r, gold[q]); scrubs += n; k = json.dumps(it, sort_keys=True, ensure_ascii=False)
            if k in seen: shared.append((a, q, seen[k])); continue
            seen[k] = (a, q); items.append((a, q, it))
    rng.shuffle(items); used = set(used); mapping, main = [], []
    for a, q, it in items:
        while (i := "SCJ-"+"".join(rng.choice("0123456789abcdef") for _ in range(10))) in used: pass
        used.add(i); main.append(dict(it, item_id=i)); mapping.append(dict(item_id=i, config=a, qid=q))
    by = {(m["config"], m["qid"]): x for m, x in zip(mapping, main)}; mapping += [dict(item_id=by[k]["item_id"], config=a, qid=q) for a, q, k in shared]; ids = {(m["config"], m["qid"]): m["item_id"] for m in mapping}; full = {x["item_id"]: x for x in main}
    rep = list({ids[p["config"], p["qid"]]: 0 for p in pairs if (p["config"], p["qid"]) in ids}); rng.shuffle(rep); rep = [full[i] for i in rep]; (out/"packets").mkdir(parents=True); files = {}
    for name, xs in (("main", main), ("repeat", rep)):
        for k in range(0, len(xs), 25): f = f"{name}_packet_{k//25+1:02}.jsonl"; files[f] = dict(items=len(xs[k:k+25]), sha256=P.write_jl(out/"packets"/f, xs[k:k+25]))
    man = dict(version="SL26-RP1-STAGEF-JUDGE-PACKETS-V1", seed=seed, main=len(main), repeat=len(rep), packets=files, generation_failures=len(failed), identity_strings_redacted=scrubs, shared_answers=len(shared), mapping_sha256=P.write_jl(out/"TREATMENT_MAPPING_SEALED.jsonl", mapping)); (out/"PACKETS_MANIFEST.json").write_text(json.dumps(man, indent=1), "utf8"); return man
def used(): return {r["item_id"] for p in (C/"execution_cpu/full/evaluation", R/"stage_d/evaluation", R/"stage_e/evaluation") for r in P.jl(p/"TREATMENT_MAPPING_SEALED.jsonl")}
def gold(): assert hashlib.sha256(GOLD.read_bytes()).hexdigest() == "e4f4c52dd98d89c6005aaa32b70c532c67993795a05cef82f744ac84bfd37ef9"; return P.gold_view(C0, GOLD)
def sample(g):
    rng = random.Random(SEED); pick = lambda k, n: rng.sample(sorted(q for q in g if g[q]["answer_kind"] == k), n)
    return [dict(config=a, qid=q) for a in ("G024", "G024R") for k, n in (("ABSTENTION_OR_INSUFFICIENT_EVIDENCE", 2), ("DIRECT", 5), ("MULTI_SOURCE", 2), ("SOURCE_CONFLICT", 1)) for q in pick(k, n)]
def f1(j000r, out):
    g = gold(); e = R/"stage_e"; m = build({"G024": (P.jl(e/"contexts/G024.bundle.jsonl"), P.jl(e/"evaluation/j000/G024.j000.jsonl")), "G024R": (P.jl(F/"adaptive/contexts/G024R.bundle.jsonl"), j000r)}, json.loads((F/"judge/REPEAT_SAMPLE_F1.json").read_bytes())["pairs"], g, out, used())
    old = {x["item_id"]: x for p in (e/"evaluation/packets").glob("main_*.jsonl") for x in P.jl(p)}; was = {r["qid"]: old[r["item_id"]] for r in P.jl(e/"evaluation/TREATMENT_MAPPING_SEALED.jsonl") if r["config"] == "G024"}; now = {x["item_id"]: x for p in (out/"packets").glob("main_*.jsonl") for x in P.jl(p)}
    drop = lambda x: {k: v for k, v in x.items() if k != "item_id"}; assert all(drop(now[r["item_id"]]) == drop(was[r["qid"]]) for r in P.jl(out/"TREATMENT_MAPPING_SEALED.jsonl") if r["config"] == "G024"); return m  # judged content of G024 identical to Stage E
if __name__ == "__main__":
    assert __debug__
    if sys.argv[1] == "sample": (F/"judge").mkdir(exist_ok=True); p = sample(gold()); (F/"judge/REPEAT_SAMPLE_F1.json").open("x").write(json.dumps(dict(seed=SEED, drawn_before_outputs=True, pairs=p), indent=1)); print(len(p))
    else: print({k: v for k, v in f1(P.jl(F/"evaluation/j000/G024R.j000.jsonl"), F/"evaluation").items() if k != "packets"})
