"""C00 reuse for Stage E: unchanged Stage C records and fingerprint, the 27 identical G021 prompts, and the G028 / G021@3000,6000 no-effect claims."""
import json, sys
from pathlib import Path
E = Path(__file__).resolve().parents[1]; R = E.parent; X = R/"stage_c/execution_cpu/full"; J = lambda p: json.loads(p.read_bytes()); L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]
import hashlib; sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
old = J(R/"stage_d/C00_REUSE.json"); rec = J(next((X/"raw/G010B/receipts").glob("run_receipt*.json"))); fin = X/"raw/G010B/final"/rec["attempt"]; main = {r["item_key"]: r for r in L(fin/"main/generations.jsonl")}
c = J(X/"configs/G010B.json"); p = {a: L(E/f"contexts/{a}.packing.jsonl") for a in J(E/"contexts/CONTEXT_REPORT.json")}; size = J(R/"stage_e_preparation/STAGE_E_SIZING.json"); reuse = [x for x in p["G021"] if x["reuse_c00"]]
cfgs = [J(f) for f in sorted((E/"execution/configs").glob("E-*.json"))]; allowed = {"amendment", "experiment", "config_id", "output_prefix", "inputs", "expected_items", "prompt_sha256", "prompt_version", "system_sha256"}
ck = {"stage_d_reuse_status": old["status"] == "C00_GENERATION_REUSE_VALID", "reused_files_unchanged": all(sha(R/k) == v for k, v in old["reused_files"].items()),
 "configs_differ_only_in_declared_fields": len(cfgs) == 7 and all({k for k in x if x[k] != c[k]} <= allowed and set(x) == set(c) for x in cfgs),
 "g021_identical_prompts_27": len(reuse) == 27 and all(main[x["qid"]]["prompt_sha256"] == x["prompt_sha256"] and main[x["qid"]]["prompt_tokens"] == x["prompt_tokens"] for x in reuse),
 "g021_3000_6000_identical_to_c00": size["G021@3000"]["new_prompts"] == size["G021@6000"]["new_prompts"] == 0,
 "g028_greedy": c["decoding"]["temperature"] == 0.0 and c["decoding"]["top_p"] == 1.0, "g028_all_stopped_by_eos": all(r["finish_reason"] == "stop" for r in main.values()),
 "g028_longest_output_below_smallest_cap": max(r["output_tokens"] for r in main.values()) < 256}
out = dict(status="REUSE_VALID" if all(ck.values()) else "INVALID", checks=ck, longest_c00_output=max(r["output_tokens"] for r in main.values()), scope="C00 with G010B Qwen3-8B BF16, greedy, this prompt and runtime only. Caps 400 and 800 follow from the same evidence.")
(E/"REUSE_E.json").write_text(json.dumps(out, indent=1), "utf8"); print(json.dumps(out, indent=1)); assert all(ck.values())
