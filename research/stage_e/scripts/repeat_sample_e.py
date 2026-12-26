"""30 judge repeats drawn before any Stage E output: 9 C00, 3 per new condition (G021 only among questions with a new prompt)."""
import json, random, sys
from pathlib import Path
E = Path(__file__).resolve().parents[1]; C = E.parent/"stage_c"; sys.path[:0] = [str(C/"execution/scripts")]
import stagec_judge_packets as P
gold = next(p/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended/GOLDEN_CORE.jsonl" for p in E.parents if (p/"dataset_final_acceptance").exists())
g = P.gold_view(C/"bundle/c00_e004m_dense_top5.bundle.jsonl", gold); new = {r["qid"] for r in P.jl(E/"contexts/G021.packing.jsonl") if not r["reuse_c00"]}
A, D_, M, S = "ABSTENTION_OR_INSUFFICIENT_EVIDENCE", "DIRECT", "MULTI_SOURCE", "SOURCE_CONFLICT"; rng = random.Random(20261224); pairs = []
for a in ("C00", "G021", "G023", "G024", "G001", "G002", "G003", "G005"):
    for k, n in ({A: 2, D_: 4, M: 2, S: 1} if a == "C00" else {A: 1, D_: 1, M: 1}).items():
        pairs += [dict(config=a, qid=q) for q in rng.sample(sorted(q for q in g if g[q]["answer_kind"] == k and (a != "G021" or q in new)), n)]
assert len(pairs) == 30 == len({(p["config"], p["qid"]) for p in pairs})
(E/"judge/REPEAT_SAMPLE_E_V1.json").open("x").write(json.dumps(dict(seed=20261224, drawn_before_outputs=True, pairs=pairs), indent=1)); print(len(pairs))
