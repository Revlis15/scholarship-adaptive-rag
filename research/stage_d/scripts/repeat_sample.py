"""30 judge repeats drawn before any Stage D output. 10 per arm. The 10 C00 items are Stage C answers graded again (batch-drift anchor)."""
import json, random, sys
from collections import Counter
from pathlib import Path
D = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(D.parent/"stage_c/execution/scripts")]
import stagec_judge_packets as P
gold = D.parents[2]/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended/GOLDEN_CORE.jsonl"
if not gold.exists(): gold = next(p/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended/GOLDEN_CORE.jsonl" for p in D.parents if (p/"dataset_final_acceptance").exists())
g = P.gold_view(D.parent/"stage_c/bundle/c00_e004m_dense_top5.bundle.jsonl", gold)
kinds = {}
for q in sorted(g): kinds.setdefault(g[q]["answer_kind"], []).append(q)
rng = random.Random(20261223); plan = {"ABSTENTION_OR_INSUFFICIENT_EVIDENCE": 2, "DIRECT": 5, "MULTI_SOURCE": 2, "SOURCE_CONFLICT": 1}
pairs = [dict(config=a, qid=q, answer_kind=k) for a in ("C00", "C01", "C11") for k, n in sorted(plan.items()) for q in rng.sample(kinds[k], n)]
with (D/"judge/REPEAT_SAMPLE_D_V1.json").open("x") as f: json.dump(dict(seed=20261223, drawn_before_outputs=True, plan_per_arm=plan, pairs=pairs), f, indent=1)
print({k: len(v) for k, v in kinds.items()}, len(pairs), Counter(p["config"] for p in pairs))
