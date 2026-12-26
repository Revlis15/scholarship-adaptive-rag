"""Blinded Stage E packets: 484 new answers and the 73 C00 answers under new ids, shuffled together, plus 30 repeats. Prints counts only."""
import hashlib, json, random, sys
from pathlib import Path
D = Path(__file__).resolve().parents[1]; R = D.parent; C = R/"stage_c"; E = D/"evaluation"; OUT = E/"packets"; X = C/"execution_cpu/full"
sys.path[:0] = [str(C/"execution/scripts")]
import stagec_judge_packets as P
SEED = 20261224; sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest(); ARMS = ("G021", "G023", "G024", "G001", "G002", "G003", "G005")
gold = next(p/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended/GOLDEN_CORE.jsonl" for p in D.parents if (p/"dataset_final_acceptance").exists())
assert __debug__ and sha(gold) == "e4f4c52dd98d89c6005aaa32b70c532c67993795a05cef82f744ac84bfd37ef9" and not OUT.exists()
g = P.gold_view(C/"bundle/c00_e004m_dense_top5.bundle.jsonl", gold); items, scrubs, failed, reuse = [], 0, [], []
for a in ("C00", *ARMS):
    b = {r["qid"]: r for r in P.jl(C/"bundle/c00_e004m_dense_top5.bundle.jsonl" if a == "C00" else D/f"contexts/{a}.bundle.jsonl")}
    same = set() if a == "C00" else {r["qid"] for r in P.jl(D/f"contexts/{a}.packing.jsonl") if r["reuse_c00"]}
    for r in sorted(P.jl(X/"j000/G010B.j000.jsonl" if a == "C00" else E/f"j000/{a}.j000.jsonl"), key=lambda r: r["qid"]):
        q = r["qid"]
        if q in same: reuse.append((a, q)); continue
        if r["generation_failure"]: failed.append([a, q]); continue
        o = r["parsed"]; ans, n = P.scrub(o["answer"]); scrubs += n; k = P.BEHAVIOUR[g[q]["answer_kind"]]
        items.append((a, q, dict(question=b[q]["question"], passages=[dict(label=p["label"], text=p["text"]) for p in b[q]["passages"]], gold_expected_behaviour=k,
            gold_required_claims=[] if k == "ABSTAIN" else [dict(index=i, claim=c["factual_component"]) for i, c in enumerate(g[q]["components"], 1)],
            answer=dict(answer=ans, citations=o["citations"], insufficient=o["insufficient"]))))
old = P.jl(X/"evaluation/TREATMENT_MAPPING_SEALED.jsonl"); used = {r["item_id"] for r in old} | {r["item_id"] for r in P.jl(R/"stage_d/evaluation/TREATMENT_MAPPING_SEALED.jsonl")}
oldi = {x["item_id"]: x for p in (X/"evaluation/packets").glob("dev_packet_*.jsonl") for x in P.jl(p)}; c00 = {r["qid"]: oldi[r["item_id"]] for r in old if r["config"] == "G010B"}
assert len(c00) == 73 and all(it == {k: v for k, v in c00[q].items() if k != "item_id"} for a, q, it in items if a == "C00")  # judged content identical to Stage C
rng = random.Random(SEED); rng.shuffle(items); mapping, main = [], []
for a, q, it in items:
    while (i := "SCJ-"+"".join(rng.choice("0123456789abcdef") for _ in range(10))) in used: pass
    used.add(i); it["item_id"] = i; main.append(it); mapping.append(dict(item_id=i, config=a, qid=q))
by = {(m["config"], m["qid"]): x for m, x in zip(mapping, main)}
rep = [x for p in json.loads((D/"judge/REPEAT_SAMPLE_E_V1.json").read_bytes())["pairs"] if (x := by.get((p["config"], p["qid"])))]; rng.shuffle(rep)
mapping += [dict(item_id=by["C00", q]["item_id"], config=a, qid=q) for a, q in reuse]; OUT.mkdir(); files = {}
for name, xs in (("main", main), ("repeat", rep)):
    for k in range(0, len(xs), 25): f = f"{name}_packet_{k//25+1:02}.jsonl"; files[f] = dict(items=len(xs[k:k+25]), sha256=P.write_jl(OUT/f, xs[k:k+25]))
man = dict(version="SL26-RP1-STAGEE-JUDGE-PACKETS-V1", seed=SEED, main=len(main), repeat=len(rep), packets=files, generation_failures=len(failed), identity_strings_redacted=scrubs, reused_from_c00=len(reuse),
           c00_per_packet=[sum(m["config"] == "C00" for m in mapping[k:min(k+25, len(main))]) for k in range(0, len(main), 25)], mapping_sha256=P.write_jl(E/"TREATMENT_MAPPING_SEALED.jsonl", mapping))
(E/"PACKETS_MANIFEST.json").write_text(json.dumps(man, indent=1), "utf8"); print({k: v for k, v in man.items() if k != "packets"}, len(files))
