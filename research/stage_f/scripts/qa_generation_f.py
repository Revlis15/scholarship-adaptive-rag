"""Verify the mirrored Stage F1 run end to end, then run the frozen J000. Counts only."""
import json, os, sys
from collections import Counter
from pathlib import Path
D = Path(__file__).resolve().parents[1]; C = D.parent/"stage_c"; X = D/"exec"
sys.path[:0] = [str(D/"exec"), str(D/"scripts"), str(C/"execution_cpu/full"), str(C/"execution_cpu/scripts"), str(C/"execution/scripts")]
import stage_f_gen as s
g, v = s.g, s.v3; J = lambda p: json.loads(p.read_bytes()); L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]
assert __debug__; os.environ["IMAGE_REF"] = v.IMAGE; g.VERSION = s.version(); summary = {}
gold = next(p/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended" for p in D.parents if (p/"dataset_final_acceptance").exists())
assert g.sha_file(gold/"QREL_DOCUMENT_LEVEL.jsonl") == "29a674a33661f7f8663fa0ee6ec4854fc40dd9873fb6d2a493997ed1f81a129b"
import stagec_run_j000 as R
c00 = {x["item_key"]: x for x in L(next((C/"execution_cpu/full/raw/G010B/final").rglob("main/generations.jsonl")))}
for arm, meta in s.ITEMS.items():
    pin, N = meta["sha256"], meta["n"]
    a = arm[2:]; base = X/"raw"/arm; cf = X/f"configs/{arm}.json"; cfg = J(cf); items = {i["item_key"]: i for i in v.check_inputs((D/f"adaptive/contexts/{a}.items.jsonl").read_bytes(), pin, N)}
    receipts = [J(p) for p in (base/"receipts").glob("run_receipt.*.json")]; r, = [r for r in receipts if r["status"] == "COMPLETED"]; st = r["steps"]["staging"]
    assert r["version"] == g.VERSION and r["config_sha256"] == g.sha_file(cf) and r["environment"]["image_ref"] == v.IMAGE and r["steps"]["eq2_token_counts"]["status"] == "PASS"
    for grp in ("model_files", "inputs"):
        for k, p in cfg[grp].items(): f = st["files"][grp+"/"+k]; assert f["ok"] and all(p[t] == f[t] for t in ("generation", "sha256"))
    fp = g.fingerprint(cfg, g.sha_file(cf), st); assert r["run_fingerprint"] == fp; out = base/"final"/r["attempt"]
    for k, m in r["outputs"].items(): assert g.sha_file(out/k) == m["sha256"]
    pack = {x["qid"]: x for x in L(D/f"adaptive/contexts/{a}.packing.jsonl")}; hs = {x["item_key"]: g.sha_bytes(x["prompt"].encode()) for x in L(out/"rendered_prompts.jsonl")}
    assert list(hs) == list(items) and all(hs[q] == pack[q]["prompt_sha256"] for q in hs); ph, res = {}, {}
    for phase, n in (("main", N), ("repeat", 10)):
        want = list(items)[:n]; rec = L(out/phase/"generations.jsonl"); assert [x["item_key"] for x in rec] == want and sorted(p.stem for p in (base/phase/"items").glob("*.json")) == sorted(want)
        for x in rec:
            q = x["item_key"]; ck = J(base/phase/"items"/(q+".json")); assert ck == g.Store.seal(ck); assert len(ck.pop("prompt_token_ids")) == x["prompt_tokens"] == pack[q]["prompt_tokens"] and ck == x
            assert x["run_fingerprint"] == fp and x["prompt_sha256"] == hs[q] and x["answer_text"] == x["raw_text"] and all(x[t] == z for t, z in v.extra(items[q], cfg, x["raw_text"]).items() if t != "retry_history")
        ph[phase] = rec; S = r["steps"]["pass_"+phase]
        res[phase] = dict(n=n, finish=dict(Counter(x["finish_reason"] for x in rec)), prompt_tokens=sum(x["prompt_tokens"] for x in rec), output_tokens=sum(x["output_tokens"] for x in rec), wall_s=S["seconds_this_attempt"])
    res |= dict(repeat_token_identical=sum(x["output_token_ids"] == y["output_token_ids"] for x, y in zip(ph["main"], ph["repeat"])), load_s=r["steps"]["model_load"]["seconds"], stage_s=st["seconds"],
        peak_gib=r["host_mem_peak_gib"], cpu=r["environment"].get("cpu_model"), activation=r["precision"]["activation_dtype"], attempts=len(receipts))
    new = {x["item_key"]: x for x in ph["main"]}; reuse = [q for q in pack if pack[q]["reuse_g024"]]; assert set(new) == set(pack)-set(reuse) and len(pack) == 73
    full = [new.get(q) or c00[q] for q in pack]; assert all(x["prompt_sha256"] == pack[x["item_key"]]["prompt_sha256"] for x in full)
    comp = D/f"evaluation/composed/{a}.generations.jsonl"; comp.parent.mkdir(exist_ok=True); comp.write_text("".join(json.dumps(x, ensure_ascii=False, sort_keys=True)+"\n" for x in full), "utf8", newline="\n"); res["reused_c00"] = len(reuse)
    sys.argv = ["j000", str(D/f"adaptive/contexts/{a}.bundle.jsonl"), str(gold/"GOLDEN_CORE.jsonl"), str(gold/"QREL_DOCUMENT_LEVEL.jsonl"), str(comp), a, str(D/"evaluation/j000")]; R.main()
    js = L(D/f"evaluation/j000/{a}.j000.jsonl"); res["j000"] = dict(format=dict(Counter(x["format"] for x in js)), generation_failures=sum(x["generation_failure"] for x in js), invalid_citations=sum(x.get("citation_valid") is False for x in js))
    summary[a] = res
(D/"evaluation/GENERATION_SUMMARY.json").write_text(json.dumps(summary, indent=1), "utf8"); print(json.dumps(summary, indent=1))
