"""Blinded Stage D packets. Same item format, redaction and Gold view as SL26-RP1-STAGEC-JUDGE-PACKETS-V1. Prints counts only."""
import hashlib, json, random, sys
from pathlib import Path
D = Path(__file__).resolve().parents[1]; C = D.parent/"stage_c"; E = D/"evaluation"; OUT = E/"packets"
sys.path[:0] = [str(C/"execution/scripts")]
import stagec_judge_packets as P
SEED = 20261223; sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
gold = next(p/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended/GOLDEN_CORE.jsonl" for p in D.parents if (p/"dataset_final_acceptance").exists())
assert __debug__ and sha(gold) == "e4f4c52dd98d89c6005aaa32b70c532c67993795a05cef82f744ac84bfd37ef9" and not OUT.exists()
g = P.gold_view(C/"bundle/c00_e004m_dense_top5.bundle.jsonl", gold); OUT.mkdir()
items, scrubs, failed = [], 0, []
for a in ("C01", "C11"):
    b = {r["qid"]: r for r in P.jl(D/f"contexts/{a}.bundle.jsonl")}
    for r in sorted(P.jl(E/f"j000/{a}.j000.jsonl"), key=lambda r: r["qid"]):
        q = r["qid"]
        if r["generation_failure"]: failed.append([a, q]); continue
        o = r["parsed"]; ans, n = P.scrub(o["answer"]); scrubs += n; k = P.BEHAVIOUR[g[q]["answer_kind"]]
        items.append((a, q, dict(question=b[q]["question"], passages=[dict(label=p["label"], text=p["text"]) for p in b[q]["passages"]], gold_expected_behaviour=k,
            gold_required_claims=[] if k == "ABSTAIN" else [dict(index=i, claim=c["factual_component"]) for i, c in enumerate(g[q]["components"], 1)],
            answer=dict(answer=ans, citations=o["citations"], insufficient=o["insufficient"]))))
old = {(r["config"], r["qid"]): r["item_id"] for r in P.jl(C/"execution_cpu/full/evaluation/TREATMENT_MAPPING_SEALED.jsonl")}
oldi = {x["item_id"]: x for p in (C/"execution_cpu/full/evaluation/packets").glob("dev_packet_*.jsonl") for x in P.jl(p)}
rng = random.Random(SEED); rng.shuffle(items); used = set(old.values()); mapping, main = [], []
for a, q, it in items:
    while (i := "SCJ-"+"".join(rng.choice("0123456789abcdef") for _ in range(10))) in used: pass
    used.add(i); it["item_id"] = i; main.append(it); mapping.append(dict(item_id=i, config=a, qid=q))
by = {(m["config"], m["qid"]): x for m, x in zip(mapping, main)}
rep = [by.get((p["config"], p["qid"])) if p["config"] != "C00" else oldi[old["G010B", p["qid"]]] for p in json.loads((D/"judge/REPEAT_SAMPLE_D_V1.json").read_bytes())["pairs"]]
rep = [x for x in rep if x]; rng.shuffle(rep)
mapping += [dict(item_id=old["G010B", q], config="C00", qid=q) for q in sorted(g)]
files = {}
for name, xs in (("main", main), ("repeat", rep)):
    for k in range(0, len(xs), 25): f = f"{name}_packet_{k//25+1:02}.jsonl"; files[f] = dict(items=len(xs[k:k+25]), sha256=P.write_jl(OUT/f, xs[k:k+25]))
man = dict(version="SL26-RP1-STAGED-JUDGE-PACKETS-V1", seed=SEED, main=len(main), repeat=len(rep), packets=files, generation_failures=len(failed), identity_strings_redacted=scrubs,
           mapping_sha256=P.write_jl(E/"TREATMENT_MAPPING_SEALED.jsonl", mapping))
(E/"PACKETS_MANIFEST.json").write_text(json.dumps(man, indent=1), "utf8"); print(json.dumps(man, indent=1))
