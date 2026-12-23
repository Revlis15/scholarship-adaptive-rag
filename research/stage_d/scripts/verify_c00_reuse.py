"""Field-by-field proof that the Stage C G010B records are the C00 arm of Stage D."""
import json, sys, hashlib
from pathlib import Path
D = Path(__file__).resolve().parents[1]; C = D.parent/"stage_c"; X = C/"execution_cpu/full"
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); J = lambda p: json.loads(Path(p).read_bytes())
rows = lambda p: [json.loads(x) for x in Path(p).read_text("utf8").split("\n") if x.strip()]
b = J(X/"configs/G010B.json"); new = {a: J(D/f"execution/configs/D-{a}.json") for a in ("C01", "C11")}
base = X/"raw/G010B"; rec = J(next((base/"receipts").glob("run_receipt*.json"))); fin = base/"final"/rec["attempt"]
items = rows(C/"execution/inputs/stagec_inputs_dev73_c00_v1.jsonl"); order = [x["item_key"] for x in items]
prompts = {r["item_key"]: r["prompt"] for r in rows(fin/"rendered_prompts.jsonl")}; pack = {r["qid"]: r for r in rows(D/"contexts/C00.packing.jsonl")}
main, rep = rows(fin/"main/generations.jsonl"), rows(fin/"repeat/generations.jsonl")
same = lambda k: all(c[k] == b[k] for c in new.values()); st = rec["steps"]["staging"]["files"]
ck = {
 "question_ids_and_order": [r["item_key"] for r in main] == order and all([x["item_key"] for x in rows(D/f"contexts/{a}.items.jsonl")] == order for a in new),
 "dataset_split": sha(C/"execution/inputs/stagec_inputs_dev73_c00_v1.jsonl") == b["inputs"]["items.jsonl"]["sha256"] == st["inputs/items.jsonl"]["sha256"] == J(D/"contexts/CONTEXT_REPORT.json")["arms"]["C00"]["items_sha256"],
 "evidence_text_order_labels_rendering": J(D/"contexts/CONTEXT_REPORT.json")["arms"]["C00"]["bundle_sha256"] == sha(C/"bundle/c00_e004m_dense_top5.bundle.jsonl"),
 "retrieval_ranking": J(D/"contexts/CONTEXT_REPORT.json")["arms"]["C00"]["ranking_sha256"] == J(C/"bundle/c00_e004m_dense_top5.manifest.json")["inputs_sha256"]["rankings"],
 "rendered_prompt": all(hashlib.sha256(prompts[q].encode()).hexdigest() == pack[q]["prompt_sha256"] == r["prompt_sha256"] and r["prompt_tokens"] == pack[q]["prompt_tokens"] for q, r in zip(order, main)),
 "prompt_template": same("prompt_sha256") and same("prompt_version") and same("system_sha256") and same("template_kwargs"),
 "tokenizer": same("tokenizer_sha256"), "generator_revision_and_files": same("model_id") and same("revision") and same("model_files"),
 "runtime_and_precision": same("engine") and same("cpu_runtime") and rec["environment"]["image_ref"].endswith("b14c3a46a4b08852b32528643e070d57f3731cccb0fa33ef86d4f3b3f8ac36c4") and "bfloat16" in rec["precision"]["activation_dtype"],
 "sampling_seed_max_tokens": same("decoding"), "thinking_off": b["template_kwargs"] == {"enable_thinking": False},
 "generation_order_and_repeats": same("repeat_first_n") and [r["item_key"] for r in rep] == order[:10],
 "outputs_intact": all(sha(fin/k) == v["sha256"] for k, v in rec["outputs"].items()) and rec["status"] == "COMPLETED"}
ref = {p.relative_to(D.parent).as_posix(): sha(p) for p in (fin/"main/generations.jsonl", fin/"repeat/generations.jsonl", fin/"rendered_prompts.jsonl", X/"configs/G010B.json", X/"j000/G010B.j000.jsonl",
       C/"evaluation/inbox/claude/SEALED_SHA256SUMS.txt", C/"evaluation/inbox/dev_sol/packets/SEALED_SHA256SUMS.txt")}
out = dict(status="C00_GENERATION_REUSE_VALID" if all(ck.values()) else "INVALID", checks=ck, main=len(main), repeat=len(rep), cpu=rec["environment"].get("cpu_model"), reused_files=ref)
(D/"C00_REUSE.json").write_text(json.dumps(out, indent=1), "utf8"); print(json.dumps(out, indent=1)); assert all(ck.values())
